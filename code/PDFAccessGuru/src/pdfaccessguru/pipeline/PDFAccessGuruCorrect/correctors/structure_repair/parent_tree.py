"""
1.2: a tag tree without its way back from the content (no /ParentTree).

Word on a Mac ("Save as PDF", macOS Quartz PDFContext) writes a tag tree whose elements name their marked
content (page + MCID) and their links (OBJR), but no parent tree and no /StructParents on the pages. Programs
that start from the content (veraPDF, screen readers that follow the reading position) then cannot find the tag
of any text: every piece counted as "neither tagged nor decoration" (rule 7.1-3), and the fix for untagged
content (tagging/leftovers.py) skipped the file because it needs the parent tree (user feedback: many thousands
of such problems in a long report).

The parent tree is rebuilt from what the elements say: for each page (and each form XObject named by a marked
content reference) an array MCID -> element, and for each linked annotation its element. Nothing else changes;
a file that has a parent tree with entries is left alone.
"""

from __future__ import annotations

from pikepdf import Array, Dictionary, Name, Pdf, Stream

_MAX_DEPTH = 200


def _has_entries(tree) -> bool:
    if not isinstance(tree, Dictionary):
        return False
    nums = tree.get("/Nums")
    if isinstance(nums, Array) and len(nums):
        return True
    kids = tree.get("/Kids")
    return isinstance(kids, Array) and any(_has_entries(kid) for kid in kids)


def _key(holder) -> int | None:
    value = holder.get("/StructParents", holder.get("/StructParent")) if isinstance(holder, Dictionary) else None
    try:
        return None if value is None else int(value)
    except (TypeError, ValueError):
        return None


def rebuild_parent_tree(pdf: Pdf) -> int:
    """
    Make the parent tree of a tag tree that has none (see the module description). Returns how many pieces of
    marked content and annotations were linked (0 if nothing was done).
    """
    root = pdf.Root.get("/StructTreeRoot")
    if not isinstance(root, Dictionary) or root.get("/K") is None or _has_entries(root.get("/ParentTree")):
        return 0
    owners: dict[tuple, dict[int, Dictionary]] = {}      # page or form objgen -> MCID -> element
    holders: dict[tuple, Dictionary] = {}                 # objgen -> the page or form itself
    annotations: list[tuple[Dictionary, Dictionary]] = [] # (annotation, element)
    seen: set = set()

    def add(holder, mcid, element) -> None:
        if not isinstance(holder, Dictionary) or not holder.is_indirect or not element.is_indirect:
            return
        try:
            number = int(mcid)
        except (TypeError, ValueError):
            return
        if number < 0:
            return
        holders[holder.objgen] = holder
        owners.setdefault(holder.objgen, {}).setdefault(number, element)

    stack = [(kid, None, 0) for kid in reversed(_items(root.get("/K")))]
    while stack:
        node, page, depth = stack.pop()
        if not isinstance(node, Dictionary) or depth > _MAX_DEPTH:
            continue
        if node.is_indirect:
            if node.objgen in seen:
                continue
            seen.add(node.objgen)
        own_page = node.get("/Pg") if isinstance(node.get("/Pg"), Dictionary) else page
        for kid in _items(node.get("/K")):
            if isinstance(kid, Dictionary) and kid.get("/Type") == Name("/MCR"):
                stream = kid.get("/Stm")
                kid_page = kid.get("/Pg") if isinstance(kid.get("/Pg"), Dictionary) else own_page
                add(stream if isinstance(stream, Stream) else kid_page, kid.get("/MCID"), node)
            elif isinstance(kid, Dictionary) and kid.get("/Type") == Name("/OBJR"):
                target = kid.get("/Obj")
                if isinstance(target, Dictionary) and target.is_indirect and node.is_indirect:
                    annotations.append((target, node))
            elif isinstance(kid, Dictionary):
                stack.append((kid, own_page, depth + 1))
            elif kid is not None and not isinstance(kid, (Array, Name)):
                add(own_page, kid, node)
    if not owners and not annotations:
        return 0

    # Keys: the ones pages, forms and annotations already have, unless two would share one; new ones after them.
    used: set[int] = set()
    entries: dict[int, object] = {}
    waiting: list = []
    for objgen, mcids in owners.items():
        holder = holders[objgen]
        key = _key(holder)
        if key is None or key in used:
            waiting.append(holder)
            continue
        used.add(key)
        entries[key] = holder
    linked_annotations: dict[tuple, Dictionary] = {}
    for annotation, element in annotations:
        if annotation.objgen in linked_annotations:
            continue
        linked_annotations[annotation.objgen] = element
        key = _key(annotation)
        if key is None or key in used:
            waiting.append(annotation)
            continue
        used.add(key)
        entries[key] = annotation
    next_key = max(used) + 1 if used else 0
    for holder in waiting:
        entries[next_key] = holder
        holder["/StructParent" if holder.objgen in linked_annotations else "/StructParents"] = next_key
        next_key += 1

    nums = Array()
    linked = 0
    for key in sorted(entries):
        holder = entries[key]
        if holder.objgen in linked_annotations:
            nums.extend([key, linked_annotations[holder.objgen]])
            linked += 1
            continue
        mcids = owners[holder.objgen]
        array = Array([None] * (max(mcids) + 1))
        for mcid, element in mcids.items():
            array[mcid] = element
        nums.extend([key, pdf.make_indirect(array)])
        linked += len(mcids)
    root["/ParentTree"] = pdf.make_indirect(Dictionary(Nums=nums))
    root["/ParentTreeNextKey"] = next_key
    return linked


def _items(value) -> list:
    if value is None:
        return []
    return list(value) if isinstance(value, Array) else [value]


__all__ = ["rebuild_parent_tree"]
