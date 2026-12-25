"""The GoatTracker 2 playroutine sources as match trees.

Each release's playroutine sources, read from the pinned release archives
(:data:`ARCHIVES`, fetched on first use into pysidtracker's download cache and
verified by SHA-256; the sources are never shipped), are parsed into the trees
:mod:`pygoattracker.gt2match` matches a tune's code against; equal trees are kept
once.
"""

from __future__ import annotations

import io
import re
import zipfile
from functools import lru_cache
from importlib import resources
from pathlib import Path

from jennings import dasm
from jennings.dasm import Node, names, walk
from pysidtracker.fixtures import (
    CsdbFetchError,
    default_native_cache,
    fixture,
    load_manifest,
)
from pysidtracker.testing import fetch_verified

# Release archive name -> (CSDb internal file, SHA-256).
ARCHIVES = {
    "gt2_206.zip": (
        "153899/goattrk2.zip",
        "1516fff307af6f35a5c88b792ee00a1cc24d56bc34a2e7593c7aba0989b380f1",
    ),
    "gt2_235.zip": (
        "153872/goattrk2.zip",
        "f6ace73655ee1b5a5efffd3aad6189065f46f9593d8a7011bae41d87076bb1f1",
    ),
    "gt2_255.zip": (
        "153900/goattrk2.zip",
        "bef830fec5b882462c29f396d9fafe43436505b0a7792370fd100d529bc7315c",
    ),
    "gt2_261.zip": (
        "42238/goattrk2_61.zip",
        "8f3640b77094c09ee3050a1a3a3b720653e78b8d351448b9f06a3490d8c0774e",
    ),
    "gt2_265.zip": (
        "153901/GoatTracker_2.65.zip",
        "7cfec59487dc25b5b294e7302f307524a668c6f2a80b7548a1bbc7c746a0e2dd",
    ),
    "gt2_268.zip": (
        "153908/GoatTracker_2.68.zip",
        "461320c652a9696efd2d425bd546de3a4097c01fe71df552f16fc394d3a3c45a",
    ),
    "gt2_273.zip": (
        "153887/GoatTracker_2.73.zip",
        "4d24c5919f47c69791ea7b457586849621e205a20e4c3ad5eb37d1a0cbcf9563",
    ),
    "gt2_276.zip": (
        "213485/GoatTracker_2.76.zip",
        "c1b6b159ec0d37ae68599ac83be8934a71cd543e480eb5225f844b62151cea34",
    ),
    "gt2_sf11.zip": (
        "259577/goattracker2.zip",
        "b7749720d99c68af8376784ff6ab179ff2f0082750c14aa8bb6d33a63cce6339",
    ),
    "gt2stereo_259.zip": (
        "87400/gt2stereo.zip",
        "593bf314dcd8b878af973fab2f7ce3fbdd14cb215ab89e40b583d038a49ad01d",
    ),
    "gt2stereo_274.zip": (
        "153889/gt2stereo.zip",
        "b268e306f8ace430eeacea4b0e2ce4d2f43453e8703ce2e54686a038655cf80b",
    ),
    "gt2stereo_276.zip": (
        "180090/GoatTracker_2.76_Stereo.zip",
        "878a4194ecf48c48a89ba0a07fcce6d1ad27b3b1c9ec86e52160960ed0199f89",
    ),
    "gt2stereo_277.zip": (
        "213486/GoatTracker_2.77_Stereo.zip",
        "5ecfd091e49662732d9e3706017581a4b0d04d89637cfed54c5b8b129a7831c2",
    ),
}

_STORES = {"STA", "STX", "STY", "INC", "DEC"}


def _relocated(tree) -> set:
    """Equates of plain numbers used as addresses: the V2.0x virtual addresses the
    relocator rewrites, left unknown."""
    nodes = list(walk(tree))
    numbers = {n[1] for n in nodes if n[0] == "equ" and isinstance(n[2], int)}
    addressed = {
        name for n in nodes if n[0] == "op" and n[2] != "imm" for name in names(n[3])
    }
    return numbers & addressed


def _relocatable(tree, relocated: set) -> tuple:
    """``tree`` at the origin ``base``, without the equates of ``relocated``."""
    out = []
    for node in tree:
        if node[0] == "if":
            sides = (_relocatable(side, relocated) for side in node[2:])
            node = Node((*node[:2], *sides), node.line)
        elif node[0] == "org":
            node = Node(("org", "base"), node.line)
        if node[0] != "equ" or node[1] not in relocated:
            out.append(node)
    return tuple(out)


def _rewritten(tree) -> dict:
    """``{label: offsets}`` of the code bytes the source's stores rewrite."""
    out: dict = {}
    for node in walk(tree):
        if node[0] == "op" and node[1] in _STORES:
            match node[3]:
                case ("+", str(label), int(offset)):
                    out.setdefault(label, set()).add(offset)
    return {label: tuple(sorted(out[label])) for label in sorted(out)}


def parse(text: str) -> tuple:
    """``(tree, rewritten)``: the :mod:`jennings.dasm` tree of one playroutine source
    at the origin ``base`` and the operand bytes its stores rewrite
    (``{label: offsets}``)."""
    tree = dasm.parse(text)
    tree = _relocatable(tree, _relocated(tree))
    return tree, _rewritten(tree)


def archive(name: str, cache_dir=None) -> bytes:
    """Bytes of the pinned GoatTracker 2 release archive ``name`` (a download cached in
    ``cache_dir``, default pysidtracker's, and verified by SHA-256)."""
    path, sha256 = ARCHIVES[name]
    url = f"https://csdb.dk/getinternalfile.php/{path}"
    return fetch_verified(url, sha256, cache_dir=cache_dir, name=name).read_bytes()


def _sources(data: bytes):
    """``(member, text)`` of every GoatTracker 2 playroutine source in a zip
    (nested zips included)."""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for name in sorted(zf.namelist()):
            if name.lower().endswith(".zip"):
                yield from _sources(zf.read(name))
            elif (
                re.search(r"(^|/)(alt)?player\d?b?\.s$", name) and "MACOSX" not in name
            ):
                text = zf.read(name).decode("latin-1")
                if "GoatTracker V2" in text[:400]:
                    yield name, text


MANIFEST = "native_fixtures.txt"
NATIVE_MEMBER = "src/player.s"


def native_manifest() -> Path:
    """The committed manifest naming the GoatTracker 2.76 release by its CSDb id and
    SHA-256."""
    return Path(str(resources.files(__package__).joinpath(MANIFEST)))


@lru_cache(maxsize=None)
def native_release(cache_dir=None) -> tuple:
    """``(tree, rewritten)`` of GoatTracker 2.76's ``player.s``, read from the
    release archive in the native fixture cache (``cache_dir``, default
    pysidtracker's), where :class:`CsdbFetchError` says how to fill it when cold."""
    manifest = native_manifest()
    cache = Path(cache_dir) if cache_dir else default_native_cache()
    entry = load_manifest(manifest)[0]
    path = fixture(entry.sha256, cache)
    if path is None:
        raise CsdbFetchError(
            f"{entry.name} (CSDb release {entry.release_id}) is not in {cache}; "
            f"fetch it with: pysid-fixtures fetch {manifest} --cache {cache}"
        )
    with zipfile.ZipFile(path) as zf:
        return parse(zf.read(NATIVE_MEMBER).decode("latin-1"))


@lru_cache(maxsize=None)
def release(name: str, cache_dir=None) -> tuple:
    """``(tree, rewritten)`` of the playroutine ``name`` (a key of :func:`sources`,
    ``gt2_276/player``), read from its release archive alone."""
    archive_name, _, stem = name.partition("/")
    for member, text in _sources(archive(archive_name + ".zip", cache_dir)):
        if member.rsplit("/", 1)[-1][:-2] == stem:
            return parse(text)
    raise KeyError(f"no playroutine {name}")


@lru_cache(maxsize=None)
def sources() -> dict:
    """``{name: (tree, rewritten)}`` of every distinct playroutine source."""
    trees = {}
    for archive_name in ARCHIVES:
        for member, text in _sources(archive(archive_name)):
            tree = parse(text)
            if tree not in trees.values():
                trees[f"{archive_name[:-4]}/{member.rsplit('/', 1)[-1][:-2]}"] = tree
    return trees
