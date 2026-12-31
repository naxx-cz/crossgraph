"""Load JAX-RS and servlet URL mappings from web.xml."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from crossgraph.extract.xmlsafe import XML_PARSE_ERRORS, parse_xml

JAXRS_SERVLET_MARKERS = (
    "jersey.servlet.ServletContainer",
    "resteasy.plugins.server.servlet.HttpServletDispatcher",
    "resteasy.plugins.server.servlet.ResteasyServletInitializer",
    "ws.rs.core.Application",
    "cxf.jaxrs.servlet",
)
WEB_XML_NAMES = ("web.xml",)


@dataclass(frozen=True, slots=True)
class WebXmlMappings:
    jaxrs_prefix: str = ""
    servlets: dict[str, tuple[str, ...]] = field(default_factory=dict)


@lru_cache(maxsize=32)
def load_webxml(repo_root: Path) -> WebXmlMappings:
    if not repo_root.exists():
        return WebXmlMappings()
    jaxrs_prefix = ""
    servlets: dict[str, list[str]] = {}
    for path in repo_root.rglob("web.xml"):
        if not path.is_file() or any(
            part in {"target", "build", "node_modules"} for part in path.parts
        ):
            continue
        try:
            root = parse_xml(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, *XML_PARSE_ERRORS):
            continue
        file_prefix, file_servlets = _parse_web_app(root)
        if file_prefix and not jaxrs_prefix:
            jaxrs_prefix = file_prefix
        for name, patterns in file_servlets.items():
            servlets.setdefault(name, [])
            for pattern in patterns:
                if pattern not in servlets[name]:
                    servlets[name].append(pattern)
    return WebXmlMappings(
        jaxrs_prefix=jaxrs_prefix,
        servlets={name: tuple(patterns) for name, patterns in servlets.items()},
    )


def servlet_patterns_for(class_name: str, mappings: WebXmlMappings) -> tuple[str, ...]:
    if class_name in mappings.servlets:
        return mappings.servlets[class_name]
    return ()


def normalize_url_pattern(pattern: str) -> str:
    value = pattern.strip()
    if value.endswith("/*"):
        value = value[:-2]
    elif value.endswith("*"):
        value = value[:-1]
    if not value:
        return "/"
    if not value.startswith("/"):
        value = "/" + value
    return value


def _parse_web_app(root: ET.Element) -> tuple[str, dict[str, list[str]]]:
    servlet_classes: dict[str, str] = {}
    mappings: dict[str, list[str]] = {}
    for child in list(root):
        tag = _local(child.tag)
        if tag == "servlet":
            name = _child_text(child, "servlet-name")
            cls = _child_text(child, "servlet-class")
            if name:
                servlet_classes[name] = cls
        elif tag == "servlet-mapping":
            name = _child_text(child, "servlet-name")
            patterns = [
                normalize_url_pattern(item.text or "")
                for item in child
                if _local(item.tag) == "url-pattern" and (item.text or "").strip()
            ]
            if name and patterns:
                mappings.setdefault(name, []).extend(patterns)
    jaxrs_prefix = ""
    servlets: dict[str, list[str]] = {}
    for name, patterns in mappings.items():
        cls = servlet_classes.get(name, name)
        simple = cls.rsplit(".", 1)[-1]
        if _is_jaxrs_servlet(name, cls):
            if not jaxrs_prefix and patterns:
                jaxrs_prefix = "" if patterns[0] == "/" else patterns[0]
            continue
        servlets.setdefault(simple, [])
        for pattern in patterns:
            if pattern not in servlets[simple]:
                servlets[simple].append(pattern)
        servlets.setdefault(name, [])
        for pattern in patterns:
            if pattern not in servlets[name]:
                servlets[name].append(pattern)
    return jaxrs_prefix, servlets


def _is_jaxrs_servlet(servlet_name: str, servlet_class: str) -> bool:
    haystack = f"{servlet_name} {servlet_class}"
    return any(marker in haystack for marker in JAXRS_SERVLET_MARKERS)


def _child_text(element: ET.Element, name: str) -> str:
    for child in element:
        if _local(child.tag) == name:
            return (child.text or "").strip()
    return ""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]
