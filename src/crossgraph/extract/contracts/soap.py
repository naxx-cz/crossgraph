"""SOAP / WSDL / XSD parsers and server/client code extractors."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.contracts.emit import (
    call_soap_operation,
    define_schema_type,
    define_soap_operation,
    implement_soap_operation,
    line_of,
    use_schema_type,
    xsd_key,
)
from crossgraph.extract.jvm.annotations import STRING_ARG, iter_annotations
from crossgraph.extract.xmlsafe import XML_PARSE_ERRORS, parse_xml

WSDL_SUFFIXES = {".wsdl"}
XSD_SUFFIXES = {".xsd"}
CODE_LANGUAGES = {"java", "kotlin", "csharp"}

JAVA_PACKAGE = re.compile(r"^\s*package\s+([\w.]+)\s*;?", re.MULTILINE)
JAVA_CLASS = re.compile(r"\b(?:class|interface|object)\s+(?P<name>[A-Za-z_][\w]*)")
JAVA_METHOD = re.compile(
    r"(?:public|protected|private)?\s*(?:static\s+)?(?:[\w.<>,\[\]?]+\s+)+(?P<name>[A-Za-z_][\w]*)\s*\(",
)
CSHARP_METHOD = re.compile(
    r"(?:public|internal|protected)?\s*(?:static\s+)?(?:[\w.<>,\[\]?]+\s+)+(?P<name>[A-Za-z_][\w]*)\s*\(",
)
NAMED_ATTR = re.compile(
    r"""(?P<key>name|serviceName|targetNamespace|operationName|action|namespace|localPart|endpointInterface)\s*=\s*[\"'](?P<value>[^\"']+)[\"']""",
)
PAYLOAD_ROOT = re.compile(
    r"""@PayloadRoot\s*\(\s*(?P<args>(?:[^()]|\([^()]*\))*)\)""",
)
SOAP_ACTION = re.compile(r"""@SoapAction\s*\(\s*[\"'](?P<action>[^\"']+)[\"']\s*\)""")
WEB_METHOD = re.compile(r"""@WebMethod\s*(?:\((?P<args>(?:[^()]|\([^()]*\))*)\))?""")
MARSHAL_SEND = re.compile(
    r"""(?:marshalSendAndReceive|sendSourceAndReceive|sendAndReceive)\s*\(""",
)
SERVICE_CREATE = re.compile(r"""(?:Service\.create|service\.create)\s*\(""")
GET_PORT = re.compile(r"""\bget(?P<name>[A-Z][\w]*)Port\s*\(""")
PORT_CALL = re.compile(
    r"""\b(?:port|client|proxy|stub|endpoint)\s*\.\s*(?P<name>[A-Za-z_][\w]*)\s*\(""",
)
CSHARP_CONTRACT = re.compile(
    r"""\[ServiceContract(?:\s*\((?P<args>[^\]]*)\))?\]""",
)
CSHARP_OPERATION = re.compile(
    r"""\[OperationContract(?:\s*\((?P<args>[^\]]*)\))?\]""",
)
CSHARP_CLIENT = re.compile(
    r"""(?:ClientBase\s*<|ChannelFactory\s*<|\[ServiceContract)""",
)
SKIP_METHODS = {
    "equals",
    "hashCode",
    "toString",
    "getClass",
    "notify",
    "notifyAll",
    "wait",
    "main",
    "GetType",
    "Equals",
    "GetHashCode",
    "ToString",
}


def is_wsdl_file(path: Path, source: str = "", relative_path: str = "") -> bool:
    name = path.name.lower()
    if name.endswith(".wsdl") or name.endswith(".wsdl.xml"):
        return True
    if path.suffix.lower() != ".xml":
        return False
    head = (source or "")[:2500].lower()
    if "wsdl:definitions" in head or ("<definitions" in head and "wsdl" in head):
        return True
    relative = relative_path.lower()
    return "/wsdl/" in relative


def is_xsd_file(path: Path, source: str = "", relative_path: str = "") -> bool:
    name = path.name.lower()
    if name.endswith(".xsd") or name.endswith(".xsd.xml"):
        return True
    if path.suffix.lower() != ".xml":
        return False
    head = (source or "")[:2500].lower()
    return "<xs:schema" in head or "<xsd:schema" in head or "/xsd/" in relative_path.lower()


def extract_wsdl(ctx: FileContext) -> Extraction:
    result = Extraction()
    root = _parse_xml(ctx.source)
    if root is None:
        return result
    target_ns = _attr(root, "targetNamespace")
    port_types = _named_children(root, {"portType", "interface"})
    services = _named_children(root, {"service"})
    soap_actions = _soap_actions(root)
    bindings = _binding_port_types(root)
    default_service = next(iter(port_types), None) or next(iter(services), None) or ctx.path.stem

    for schema in _iter_local(root, "schema"):
        _extract_xsd_element(result, ctx, schema, fallback_ns=target_ns)

    operations: list[tuple[str, str, ET.Element]] = []
    for port_name, element in port_types.items():
        for child in element:
            if _local(child.tag) != "operation":
                continue
            op_name = (child.attrib.get("name") or "").strip()
            if op_name:
                operations.append((port_name, op_name, child))
    if not operations:
        for service_name, element in services.items():
            for child in element.iter():
                if _local(child.tag) != "operation":
                    continue
                op_name = (child.attrib.get("name") or "").strip()
                if op_name:
                    operations.append((service_name, op_name, child))

    seen: set[tuple[str, str]] = set()
    for service_name, op_name, element in operations:
        pair = (service_name, op_name)
        if pair in seen:
            continue
        seen.add(pair)
        local_part = _operation_local_part(element) or op_name
        soap_action = soap_actions.get(op_name, "")
        aliases = _wsdl_aliases(
            service_name=service_name,
            services=list(services),
            operation=op_name,
            namespace=target_ns,
            local_part=local_part,
            soap_action=soap_action,
            bindings=bindings,
        )
        extra = {
            "namespace": target_ns,
            "local_part": local_part,
            "soap_action": soap_action,
            "port_type": service_name,
            "wsdl": True,
            "aliases": aliases,
            "imports": _wsdl_imports(root),
        }
        define_soap_operation(
            result,
            ctx,
            service=service_name or default_service,
            operation=op_name,
            namespace=target_ns,
            local_part=local_part,
            line=_line_of_name(ctx.source, op_name),
            extra=extra,
        )
        if local_part:
            use_schema_type(
                result,
                ctx,
                xsd_key(target_ns, local_part),
                name=local_part,
                extra={"from_wsdl": True},
            )
    return result


def extract_xsd(ctx: FileContext) -> Extraction:
    result = Extraction()
    root = _parse_xml(ctx.source)
    if root is None:
        return result
    schema = root if _local(root.tag) == "schema" else next(_iter_local(root, "schema"), None)
    if schema is None:
        return result
    _extract_xsd_element(result, ctx, schema, fallback_ns=_attr(root, "targetNamespace"))
    return result


def extract_soap_code(ctx: FileContext) -> Extraction:
    result = Extraction()
    if ctx.language not in CODE_LANGUAGES:
        return result
    source = ctx.source
    if ctx.language == "csharp":
        _extract_wcf(ctx, result)
        return result
    if not _looks_like_soap_code(source):
        return result
    _extract_jaxws(ctx, result)
    _extract_spring_ws(ctx, result)
    _extract_soap_clients(ctx, result)
    return result


def _extract_xsd_element(
    result: Extraction,
    ctx: FileContext,
    schema: ET.Element,
    *,
    fallback_ns: str = "",
) -> None:
    target_ns = _attr(schema, "targetNamespace") or fallback_ns
    imports = []
    for child in schema:
        local = _local(child.tag)
        if local in {"import", "include"}:
            location = (child.attrib.get("schemaLocation") or child.attrib.get("location") or "").strip()
            namespace = (child.attrib.get("namespace") or "").strip()
            if location or namespace:
                imports.append({"kind": local, "location": location, "namespace": namespace})
        if local not in {"element", "complexType", "simpleType"}:
            continue
        type_name = (child.attrib.get("name") or "").strip()
        if not type_name:
            continue
        extra = {
            "schema_kind": "xsd",
            "xsd_kind": local,
            "namespace": target_ns,
            "type_name": type_name,
            "imports": imports,
        }
        define_schema_type(
            result,
            ctx,
            xsd_key(target_ns, type_name),
            name=type_name,
            line=_line_of_name(ctx.source, type_name),
            extra=extra,
        )
        type_ref = (child.attrib.get("type") or "").strip()
        if type_ref:
            ref_name = type_ref.split(":")[-1]
            if ref_name and ref_name not in _XSD_BUILTINS:
                use_schema_type(
                    result,
                    ctx,
                    xsd_key(target_ns, ref_name),
                    name=ref_name,
                    extra={"from": type_name, "schema_kind": "xsd"},
                )
        for nested in child.iter():
            nested_type = (nested.attrib.get("type") or nested.attrib.get("ref") or "").strip()
            if not nested_type:
                continue
            ref_name = nested_type.split(":")[-1]
            if ref_name and ref_name not in _XSD_BUILTINS and ref_name != type_name:
                use_schema_type(
                    result,
                    ctx,
                    xsd_key(target_ns, ref_name),
                    name=ref_name,
                    extra={"from": type_name, "schema_kind": "xsd"},
                )


def _extract_jaxws(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    annotations = iter_annotations(source)
    class_name = _first_class_name(source)
    web_service = next((item for item in annotations if item[0] == "WebService"), None)
    web_client = next((item for item in annotations if item[0] == "WebServiceClient"), None)
    service_name = class_name
    namespace = ""
    if web_service:
        attrs = _named_attrs(web_service[1])
        service_name = attrs.get("name") or class_name or service_name
        namespace = attrs.get("targetNamespace") or ""
        if attrs.get("serviceName") and not attrs.get("name"):
            service_name = attrs["serviceName"]
    if web_client and not web_service:
        attrs = _named_attrs(web_client[1])
        service_name = attrs.get("name") or class_name or service_name
        namespace = attrs.get("targetNamespace") or namespace

    methods = _annotated_methods(source, WEB_METHOD)
    if web_service and not methods:
        methods = [(name, "", start) for name, start in _public_methods(source) if name not in SKIP_METHODS]

    is_client = bool(web_client) or bool(SERVICE_CREATE.search(source))
    is_server = bool(web_service) and not is_client
    if web_service and "implements" in source and not web_client:
        is_server = True
        is_client = False

    for method_name, args, start in methods:
        attrs = _named_attrs(args)
        operation = attrs.get("operationName") or method_name
        extra = {
            "framework": "jax-ws",
            "soap_action": attrs.get("action") or "",
            "namespace": namespace,
            "class_name": class_name,
        }
        if is_server or (web_service and not is_client):
            implement_soap_operation(
                result,
                ctx,
                service=service_name,
                operation=operation,
                namespace=namespace,
                local_part=operation,
                line=line_of(source, start),
                extra=extra,
            )
        if is_client:
            call_soap_operation(
                result,
                ctx,
                service=service_name,
                operation=operation,
                namespace=namespace,
                local_part=operation,
                line=line_of(source, start),
                extra=extra,
            )

    if is_client:
        for match in PORT_CALL.finditer(source):
            operation = match.group("name")
            if operation in SKIP_METHODS or (operation.startswith("get") and operation.endswith("Port")):
                continue
            call_soap_operation(
                result,
                ctx,
                service=service_name,
                operation=operation,
                namespace=namespace,
                local_part=operation,
                line=line_of(source, match.start()),
                extra={"framework": "jax-ws", "class_name": class_name},
            )


def _extract_spring_ws(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if "@Endpoint" not in source and "@PayloadRoot" not in source and "WebServiceTemplate" not in source:
        return
    class_name = _first_class_name(source)
    soap_actions = {
        match.start(): match.group("action") for match in SOAP_ACTION.finditer(source)
    }
    if "@Endpoint" in source or "@PayloadRoot" in source:
        for match in PAYLOAD_ROOT.finditer(source):
            attrs = _named_attrs(match.group("args"))
            namespace = attrs.get("namespace") or ""
            local_part = attrs.get("localPart") or ""
            if not local_part:
                continue
            action = _nearest_action(soap_actions, match.start())
            implement_soap_operation(
                result,
                ctx,
                namespace=namespace,
                local_part=local_part,
                operation=local_part,
                line=line_of(source, match.start()),
                extra={
                    "framework": "spring-ws",
                    "soap_action": action,
                    "class_name": class_name,
                    "namespace": namespace,
                    "local_part": local_part,
                },
            )
    if "WebServiceTemplate" in source or MARSHAL_SEND.search(source):
        request_types = _request_types(source)
        if not request_types:
            request_types = [""]
        for request_type in request_types:
            local_part = request_type or class_name or "SoapRequest"
            namespace = _first_namespace(source)
            call_soap_operation(
                result,
                ctx,
                namespace=namespace,
                local_part=local_part,
                operation=local_part,
                line=_first_line(source, "marshalSendAndReceive", "sendSourceAndReceive", "WebServiceTemplate"),
                extra={
                    "framework": "spring-ws",
                    "class_name": class_name,
                    "request_type": request_type,
                    "namespace": namespace,
                    "local_part": local_part,
                },
            )


def _extract_soap_clients(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if not (SERVICE_CREATE.search(source) or GET_PORT.search(source) or "@WebServiceClient" in source):
        return
    class_name = _first_class_name(source)
    service_name = class_name
    client = next((item for item in iter_annotations(source) if item[0] == "WebServiceClient"), None)
    namespace = ""
    if client:
        attrs = _named_attrs(client[1])
        service_name = attrs.get("name") or service_name
        namespace = attrs.get("targetNamespace") or ""
    for match in PORT_CALL.finditer(source):
        operation = match.group("name")
        if operation in SKIP_METHODS:
            continue
        call_soap_operation(
            result,
            ctx,
            service=service_name,
            operation=operation,
            namespace=namespace,
            local_part=operation,
            line=line_of(source, match.start()),
            extra={"framework": "jax-ws", "class_name": class_name},
        )


def _extract_wcf(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if "[ServiceContract" not in source and "[OperationContract" not in source and "ClientBase" not in source:
        return
    class_name = _first_class_name(source)
    contract = CSHARP_CONTRACT.search(source)
    attrs = _named_attrs(contract.group("args") or "") if contract else {}
    service_name = attrs.get("Name") or attrs.get("name") or class_name
    namespace = attrs.get("Namespace") or attrs.get("namespace") or ""
    is_client = bool(CSHARP_CLIENT.search(source) and "ClientBase" in source)
    is_server = "[ServiceContract" in source and not is_client
    operations = list(CSHARP_OPERATION.finditer(source))
    if operations:
        for match in operations:
            op_attrs = _named_attrs(match.group("args") or "")
            method = _method_after(source, match.end())
            operation = op_attrs.get("Name") or op_attrs.get("name") or method
            if not operation:
                continue
            extra = {
                "framework": "wcf",
                "soap_action": op_attrs.get("Action") or op_attrs.get("action") or "",
                "class_name": class_name,
                "namespace": namespace,
            }
            if is_server or not is_client:
                implement_soap_operation(
                    result,
                    ctx,
                    service=service_name,
                    operation=operation,
                    namespace=namespace,
                    local_part=operation,
                    line=line_of(source, match.start()),
                    extra=extra,
                )
            if is_client:
                call_soap_operation(
                    result,
                    ctx,
                    service=service_name,
                    operation=operation,
                    namespace=namespace,
                    local_part=operation,
                    line=line_of(source, match.start()),
                    extra=extra,
                )
    elif is_client:
        for match in PORT_CALL.finditer(source):
            operation = match.group("name")
            if operation in SKIP_METHODS:
                continue
            call_soap_operation(
                result,
                ctx,
                service=service_name,
                operation=operation,
                namespace=namespace,
                local_part=operation,
                line=line_of(source, match.start()),
                extra={"framework": "wcf", "class_name": class_name},
            )


def _looks_like_soap_code(source: str) -> bool:
    hints = (
        "@WebService",
        "@WebMethod",
        "@WebServiceClient",
        "@Endpoint",
        "@PayloadRoot",
        "@SoapAction",
        "WebServiceTemplate",
        "marshalSendAndReceive",
        "sendSourceAndReceive",
        "Service.create",
        "javax.xml.ws",
        "jakarta.xml.ws",
        "org.springframework.ws",
        "[ServiceContract",
        "[OperationContract",
        "ClientBase",
    )
    return any(hint in source for hint in hints)


def _wsdl_aliases(
    *,
    service_name: str,
    services: list[str],
    operation: str,
    namespace: str,
    local_part: str,
    soap_action: str,
    bindings: dict[str, str],
) -> list[str]:
    aliases: list[str] = []
    for service in services:
        aliases.append(f"{service}/{operation}")
    for binding, port_type in bindings.items():
        if port_type == service_name:
            aliases.append(f"{binding}/{operation}")
    if namespace:
        aliases.append(f"{{{namespace}}}{operation}")
        if local_part:
            aliases.append(f"{{{namespace}}}{local_part}")
            if not local_part.endswith("Request"):
                aliases.append(f"{{{namespace}}}{local_part}Request")
            if operation and not operation.endswith("Request"):
                aliases.append(f"{{{namespace}}}{operation}Request")
    if soap_action:
        aliases.append(soap_action)
        aliases.append(soap_action.rstrip("/").split("/")[-1])
    unique: list[str] = []
    seen: set[str] = set()
    canonical = f"{service_name}/{operation}"
    for alias in aliases:
        value = alias.strip()
        if value and value != canonical and value not in seen:
            seen.add(value)
            unique.append(value)
    return unique


def _operation_local_part(element: ET.Element) -> str:
    for child in element:
        if _local(child.tag) not in {"input", "output"}:
            continue
        for attr in ("element", "message", "name"):
            value = (child.attrib.get(attr) or "").strip()
            if value:
                return value.split(":")[-1]
    return (element.attrib.get("name") or "").strip()


def _soap_actions(root: ET.Element) -> dict[str, str]:
    actions: dict[str, str] = {}
    for binding in _iter_local(root, "binding"):
        for operation in binding:
            if _local(operation.tag) != "operation":
                continue
            name = (operation.attrib.get("name") or "").strip()
            for child in operation.iter():
                action = (child.attrib.get("soapAction") or child.attrib.get("action") or "").strip()
                if name and action:
                    actions[name] = action
    return actions


def _binding_port_types(root: ET.Element) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for binding in _iter_local(root, "binding"):
        name = (binding.attrib.get("name") or "").strip()
        port_type = (binding.attrib.get("type") or "").strip().split(":")[-1]
        if name and port_type:
            mapping[name] = port_type
    return mapping


def _wsdl_imports(root: ET.Element) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    for element in root.iter():
        local = _local(element.tag)
        if local not in {"import", "include"}:
            continue
        location = (
            element.attrib.get("location")
            or element.attrib.get("schemaLocation")
            or ""
        ).strip()
        namespace = (element.attrib.get("namespace") or "").strip()
        if location or namespace:
            found.append({"kind": local, "location": location, "namespace": namespace})
    return found


def _named_children(root: ET.Element, tags: set[str]) -> dict[str, ET.Element]:
    found: dict[str, ET.Element] = {}
    for element in root.iter():
        if _local(element.tag) not in tags:
            continue
        name = (element.attrib.get("name") or "").strip()
        if name:
            found[name] = element
    return found


def _iter_local(root: ET.Element, tag_name: str):
    for element in root.iter():
        if _local(element.tag) == tag_name:
            yield element


def _named_attrs(args: str) -> dict[str, str]:
    found: dict[str, str] = {}
    if not args:
        return found
    for match in NAMED_ATTR.finditer(args):
        found[match.group("key")] = match.group("value")
    if not found:
        strings = STRING_ARG.findall(args)
        if strings:
            found["value"] = strings[0]
    # C# / mixed-case keys
    for match in re.finditer(
        r"""(?P<key>Name|Namespace|Action|ReplyAction)\s*=\s*[\"'](?P<value>[^\"']+)[\"']""",
        args,
    ):
        found[match.group("key")] = match.group("value")
    return found


def _annotated_methods(source: str, pattern: re.Pattern[str]) -> list[tuple[str, str, int]]:
    found: list[tuple[str, str, int]] = []
    for match in pattern.finditer(source):
        method = _method_after(source, match.end())
        if method:
            found.append((method, match.groupdict().get("args") or "", match.start()))
    return found


def _public_methods(source: str) -> list[tuple[str, int]]:
    found: list[tuple[str, int]] = []
    for match in JAVA_METHOD.finditer(source):
        name = match.group("name")
        if name and name[0].islower():
            found.append((name, match.start()))
    return found


def _method_after(source: str, index: int) -> str:
    window = source[index : index + 400]
    match = JAVA_METHOD.search(window) or CSHARP_METHOD.search(window)
    return match.group("name") if match else ""


def _first_class_name(source: str) -> str:
    match = JAVA_CLASS.search(source)
    return match.group("name") if match else ""


def _request_types(source: str) -> list[str]:
    names: list[str] = []
    for match in re.finditer(r"\b([A-Z][\w]+(?:Request|Payload|Message))\b", source):
        name = match.group(1)
        if name not in names:
            names.append(name)
    return names


def _first_namespace(source: str) -> str:
    match = re.search(r"""(?:namespace|targetNamespace|NAMESPACE)\s*=\s*[\"']([^\"']+)[\"']""", source)
    if match:
        return match.group(1)
    match = re.search(r"""[\"'](https?://example\.com/[^\"']+)[\"']""", source)
    return match.group(1) if match else ""


def _nearest_action(actions: dict[int, str], index: int) -> str:
    if not actions:
        return ""
    nearest = min(actions, key=lambda pos: abs(pos - index))
    if abs(nearest - index) < 240:
        return actions[nearest]
    return ""


def _first_line(source: str, *needles: str) -> int | None:
    positions = [source.find(needle) for needle in needles if needle in source]
    positions = [pos for pos in positions if pos >= 0]
    if not positions:
        return None
    return line_of(source, min(positions))


def _line_of_name(source: str, name: str) -> int | None:
    index = source.find(name)
    if index < 0:
        return None
    return line_of(source, index)


def _parse_xml(source: str) -> ET.Element | None:
    try:
        return parse_xml(source)
    except XML_PARSE_ERRORS:
        return None


def _attr(element: ET.Element, *names: str) -> str:
    wanted = set(names)
    for key, value in element.attrib.items():
        if _local(key) in wanted and value and str(value).strip():
            return str(value).strip()
    return ""


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1]


_XSD_BUILTINS = {
    "string",
    "boolean",
    "decimal",
    "float",
    "double",
    "int",
    "integer",
    "long",
    "short",
    "byte",
    "date",
    "dateTime",
    "time",
    "anyType",
    "anySimpleType",
    "QName",
    "ID",
    "IDREF",
    "NCName",
    "token",
    "normalizedString",
    "base64Binary",
    "hexBinary",
}
