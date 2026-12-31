"""Parse untrusted repository XML with defusedxml."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring as _defused_fromstring

# Callers treat parse failures as "skip this file".
XML_PARSE_ERRORS = (ET.ParseError, DefusedXmlException)


def parse_xml(source: str) -> ET.Element:
    """Return the document root, rejecting DTDs, entities, and external references."""
    return _defused_fromstring(source)
