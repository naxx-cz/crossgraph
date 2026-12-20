"""Code-side BPMN / DMN / Zeebe extractors for Java, Kotlin, JS/TS, Python, and Go."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.bpmn.emit import (
    evaluate_decision,
    handle_task,
    line_of,
    owner_id,
    receive_message,
    send_message,
    start_process,
)
from crossgraph.extract.jvm.annotations import STRING_ARG, iter_annotations
from crossgraph.ids import symbol_id
from crossgraph.models import Node, NodeKind, SymbolKind

JAVA_PACKAGE = re.compile(r"^\s*package\s+([\w.]+)\s*;?", re.MULTILINE)
JAVA_CLASS = re.compile(
    r"\b(?:class|object)\s+(?P<name>[A-Za-z_][\w]*)"
    r"(?:\s+extends\s+(?P<extends>[\w.<>,\s]+))?"
    r"(?:\s+implements\s+(?P<implements>[\w.<>,\s]+))?"
    r"(?:\s*:\s*(?P<kotlin>[^{\n]+))?",
)
DELEGATE_TYPES = (
    "JavaDelegate",
    "ActivityBehavior",
    "ExternalTaskHandler",
    "DelegateExecution",
)
BEAN_ANNOTATIONS = {"Component", "Service", "Named", "Repository"}
WORKFLOW_HINT = re.compile(
    r"JavaDelegate|ActivityBehavior|ExternalTaskHandler|ExternalTaskSubscription|"
    r"FlowableExternalWorker|externalTaskClient|externalWorkerClient|"
    r"startProcessInstanceByKey|startProcessInstanceByMessage|correlateMessage|"
    r"messageEventReceived|signalEventReceived|createMessageCorrelation|"
    r"decisionKey|evaluateDecisionTableByKey|JobWorker|ZeebeWorker|"
    r"newWorker\s*\(|jobType\s*\(|bpmnProcessId|messageName|decisionId|"
    r"createWorker|createProcessInstance|publishMessage|taskType|"
    r"run_process|publish_message|task_type|JobType|BPMNProcessId|MessageName|"
    r"zeebe|Zeebe|flowable|Flowable|camunda|Camunda|activiti|Activiti",
)

START_BY_KEY = re.compile(
    r"""startProcessInstanceByKey\s*\(\s*(?:processDefinitionKey\s*=\s*)?[\"'](?P<key>[^\"']+)[\"']""",
)
START_BY_MESSAGE = re.compile(
    r"""startProcessInstanceByMessage\s*\(\s*(?:messageName\s*=\s*)?[\"'](?P<msg>[^\"']+)[\"']""",
)
CORRELATE = re.compile(
    r"""(?:correlateMessage|createMessageCorrelation)\s*\(\s*(?:messageName\s*=\s*)?[\"'](?P<msg>[^\"']+)[\"']""",
)
MESSAGE_RECEIVED = re.compile(
    r"""messageEventReceived\s*\(\s*[\"'](?P<msg>[^\"']+)[\"']""",
)
SIGNAL_RECEIVED = re.compile(
    r"""signalEventReceived\s*\(\s*[\"'](?P<sig>[^\"']+)[\"']""",
)
DECISION_KEY = re.compile(
    r"""(?:decisionKey|evaluateDecisionTableByKey|evaluateDecisionByKey)\s*\(\s*[\"'](?P<key>[^\"']+)[\"']""",
)
EXTERNAL_SUBSCRIBE = re.compile(
    r"""(?:externalTaskClient|externalWorkerClient|worker)\s*\.\s*subscribe\s*\(\s*[\"'](?P<topic>[^\"']+)[\"']""",
)
ZEEBE_JOB_TYPE = re.compile(
    r"""(?:jobType|JobType)\s*\(\s*[\"'](?P<topic>[^\"']+)[\"']""",
)
ZEEBE_PROCESS = re.compile(
    r"""(?:bpmnProcessId|BPMNProcessId)\s*\(\s*[\"'](?P<key>[^\"']+)[\"']""",
)
ZEEBE_MESSAGE = re.compile(
    r"""(?:messageName|MessageName)\s*\(\s*[\"'](?P<msg>[^\"']+)[\"']""",
)
ZEEBE_DECISION = re.compile(
    r"""(?:newEvaluateDecisionCommand\s*\(\s*\)[\s\S]{0,300}?)?(?:decisionId|DecisionId)\s*\(\s*[\"'](?P<key>[^\"']+)[\"']""",
)
JS_CREATE_WORKER = re.compile(
    r"""createWorker\s*\(\s*\{[\s\S]{0,400}?taskType\s*:\s*[\"'](?P<topic>[^\"']+)[\"']""",
)
JS_CREATE_PROCESS = re.compile(
    r"""createProcessInstance(?:WithResult)?\s*\(\s*\{[\s\S]{0,400}?bpmnProcessId\s*:\s*[\"'](?P<key>[^\"']+)[\"']""",
)
JS_PUBLISH = re.compile(
    r"""publishMessage\s*\(\s*\{[\s\S]{0,400}?name\s*:\s*[\"'](?P<msg>[^\"']+)[\"']""",
)
JS_EVALUATE = re.compile(
    r"""evaluateDecision\s*\(\s*\{[\s\S]{0,400}?decisionId\s*:\s*[\"'](?P<key>[^\"']+)[\"']""",
)
PY_WORKER_TASK = re.compile(
    r"""@\w+\.task\s*\(\s*(?:task_type\s*=\s*)?[\"'](?P<topic>[^\"']+)[\"']""",
)
PY_RUN_PROCESS = re.compile(
    r"""run_process\s*\(\s*(?:bpmn_process_id\s*=\s*)?[\"'](?P<key>[^\"']+)[\"']""",
)
PY_PUBLISH = re.compile(
    r"""publish_message\s*\(\s*(?:name\s*=\s*)?[\"'](?P<msg>[^\"']+)[\"']""",
)
PY_EVALUATE = re.compile(
    r"""evaluate_decision\s*\(\s*(?:decision_id\s*=\s*)?[\"'](?P<key>[^\"']+)[\"']""",
)
CLASS_DECL = re.compile(r"\b(?:class|object)\s+([A-Za-z_][\w]*)")
JAVA_METHOD = re.compile(
    r"(?:public|protected|private|fun|override|suspend|static|\s)+[\w.<>,\[\]?]+\s+(?P<name>[A-Za-z_][\w]*)\s*\(",
)
KOTLIN_FUN = re.compile(r"\bfun\s+(?P<name>[A-Za-z_][\w]*)\s*\(")
PY_DEF = re.compile(r"^\s*(?:async\s+)?def\s+(?P<name>[A-Za-z_][\w]*)\s*\(", re.MULTILINE)
JS_FUNC = re.compile(
    r"(?:function\s+(?P<fn>[A-Za-z_][\w]*)|(?:const|let|var)\s+(?P<asg>[A-Za-z_][\w]*)\s*=)",
)
GO_FUNC = re.compile(r"func\s+(?:\([^)]+\)\s+)?(?P<name>[A-Za-z_][\w]*)\s*\(")


def extract_bpmn_code(ctx: FileContext) -> Extraction:
    result = Extraction()
    language = ctx.language
    if language not in {"java", "kotlin", "javascript", "typescript", "tsx", "python", "go"}:
        return result
    if not WORKFLOW_HINT.search(ctx.source):
        return result
    if language in {"java", "kotlin"}:
        _extract_jvm(ctx, result)
    elif language in {"javascript", "typescript", "tsx"}:
        _extract_js(ctx, result)
    elif language == "python":
        _extract_python(ctx, result)
    elif language == "go":
        _extract_go(ctx, result)
    return result


def default_bean_name(class_name: str) -> str:
    if not class_name:
        return class_name
    if len(class_name) > 1 and class_name[0].isupper() and class_name[1].isupper():
        return class_name
    return class_name[0].lower() + class_name[1:]


def _extract_jvm(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    package_match = JAVA_PACKAGE.search(source)
    package = package_match.group(1) if package_match else ""
    annotations = iter_annotations(source)

    for match in JAVA_CLASS.finditer(source):
        class_name = match.group("name")
        bases = " ".join(
            part for part in (match.group("extends"), match.group("implements"), match.group("kotlin")) if part
        )
        bean_names = _bean_names_for_class(class_name, match.start(), annotations)
        is_delegate = any(token in bases for token in DELEGATE_TYPES)
        if not is_delegate and not bean_names:
            continue
        fqcn = f"{package}.{class_name}" if package else class_name
        extra = {
            "bean_names": sorted(set(bean_names or [default_bean_name(class_name)])),
            "fqcn": fqcn,
            "workflow_delegate": is_delegate,
        }
        result.nodes.append(
            Node(
                id=symbol_id(ctx.repo, ctx.relative_path, class_name, str(SymbolKind.CLASS)),
                kind=NodeKind.SYMBOL,
                name=class_name,
                qualified_name=class_name,
                repo=ctx.repo,
                path=ctx.relative_path,
                language=ctx.language,
                symbol_kind=str(SymbolKind.CLASS),
                extra=extra,
            )
        )

    for name, args, start in annotations:
        if name == "ExternalTaskSubscription":
            topic = _first_string(args)
            if topic:
                handle_task(
                    result,
                    _owners(ctx, start),
                    topic,
                    line=line_of(source, start),
                    extra={"framework": "camunda7"},
                )
        elif name == "FlowableExternalWorker":
            topic = _first_string(args)
            if topic:
                handle_task(
                    result,
                    _owners(ctx, start),
                    topic,
                    line=line_of(source, start),
                    extra={"framework": "flowable"},
                )
        elif name in {"JobWorker", "ZeebeWorker"}:
            topic = _named_or_first(args, "type")
            if topic:
                handle_task(
                    result,
                    _owners(ctx, start),
                    topic,
                    line=line_of(source, start),
                    extra={"framework": "camunda8"},
                )

    _apply_jvm_calls(ctx, result)


def _apply_jvm_calls(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    for match in START_BY_KEY.finditer(source):
        start_process(
            result,
            _owners(ctx, match.start()),
            match.group("key"),
            line=line_of(source, match.start()),
            extra={"framework": "flowable-camunda7"},
        )
    for match in START_BY_MESSAGE.finditer(source):
        send_message(
            result,
            _owners(ctx, match.start()),
            match.group("msg"),
            line=line_of(source, match.start()),
            extra={"via": "startProcessInstanceByMessage"},
        )
    for match in CORRELATE.finditer(source):
        send_message(
            result,
            _owners(ctx, match.start()),
            match.group("msg"),
            line=line_of(source, match.start()),
            extra={"framework": "flowable-camunda7"},
        )
    for match in MESSAGE_RECEIVED.finditer(source):
        receive_message(
            result,
            _owners(ctx, match.start()),
            match.group("msg"),
            line=line_of(source, match.start()),
        )
    for match in SIGNAL_RECEIVED.finditer(source):
        send_message(
            result,
            _owners(ctx, match.start()),
            match.group("sig"),
            line=line_of(source, match.start()),
            extra={"kind": "signal"},
        )
    for match in DECISION_KEY.finditer(source):
        evaluate_decision(
            result,
            _owners(ctx, match.start()),
            match.group("key"),
            line=line_of(source, match.start()),
            extra={"framework": "flowable-camunda7"},
        )
    for match in EXTERNAL_SUBSCRIBE.finditer(source):
        handle_task(
            result,
            _owners(ctx, match.start()),
            match.group("topic"),
            line=line_of(source, match.start()),
        )
    if "zeebe" in source.lower() or "Zeebe" in source or "jobType" in source or "JobWorker" in source:
        for match in ZEEBE_JOB_TYPE.finditer(source):
            handle_task(
                result,
                _owners(ctx, match.start()),
                match.group("topic"),
                line=line_of(source, match.start()),
                extra={"framework": "camunda8"},
            )
        for match in ZEEBE_PROCESS.finditer(source):
            start_process(
                result,
                _owners(ctx, match.start()),
                match.group("key"),
                line=line_of(source, match.start()),
                extra={"framework": "camunda8"},
            )
        for match in ZEEBE_MESSAGE.finditer(source):
            send_message(
                result,
                _owners(ctx, match.start()),
                match.group("msg"),
                line=line_of(source, match.start()),
                extra={"framework": "camunda8"},
            )
        for match in ZEEBE_DECISION.finditer(source):
            evaluate_decision(
                result,
                _owners(ctx, match.start()),
                match.group("key"),
                line=line_of(source, match.start()),
                extra={"framework": "camunda8"},
            )


def _extract_js(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    for match in JS_CREATE_WORKER.finditer(source):
        handle_task(
            result,
            _owners(ctx, match.start()),
            match.group("topic"),
            line=line_of(source, match.start()),
            extra={"framework": "zeebe-node"},
        )
    for match in JS_CREATE_PROCESS.finditer(source):
        start_process(
            result,
            _owners(ctx, match.start()),
            match.group("key"),
            line=line_of(source, match.start()),
            extra={"framework": "zeebe-node"},
        )
    for match in JS_PUBLISH.finditer(source):
        send_message(
            result,
            _owners(ctx, match.start()),
            match.group("msg"),
            line=line_of(source, match.start()),
            extra={"framework": "zeebe-node"},
        )
    for match in JS_EVALUATE.finditer(source):
        evaluate_decision(
            result,
            _owners(ctx, match.start()),
            match.group("key"),
            line=line_of(source, match.start()),
            extra={"framework": "zeebe-node"},
        )


def _extract_python(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    for match in PY_WORKER_TASK.finditer(source):
        handle_task(
            result,
            _owners(ctx, match.start()),
            match.group("topic"),
            line=line_of(source, match.start()),
            extra={"framework": "pyzeebe"},
        )
    for match in PY_RUN_PROCESS.finditer(source):
        start_process(
            result,
            _owners(ctx, match.start()),
            match.group("key"),
            line=line_of(source, match.start()),
            extra={"framework": "pyzeebe"},
        )
    for match in PY_PUBLISH.finditer(source):
        send_message(
            result,
            _owners(ctx, match.start()),
            match.group("msg"),
            line=line_of(source, match.start()),
            extra={"framework": "pyzeebe"},
        )
    for match in PY_EVALUATE.finditer(source):
        evaluate_decision(
            result,
            _owners(ctx, match.start()),
            match.group("key"),
            line=line_of(source, match.start()),
            extra={"framework": "pyzeebe"},
        )


def _extract_go(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    for match in ZEEBE_JOB_TYPE.finditer(source):
        handle_task(
            result,
            _owners(ctx, match.start()),
            match.group("topic"),
            line=line_of(source, match.start()),
            extra={"framework": "zeebe-go"},
        )
    for match in ZEEBE_PROCESS.finditer(source):
        start_process(
            result,
            _owners(ctx, match.start()),
            match.group("key"),
            line=line_of(source, match.start()),
            extra={"framework": "zeebe-go"},
        )
    for match in ZEEBE_MESSAGE.finditer(source):
        send_message(
            result,
            _owners(ctx, match.start()),
            match.group("msg"),
            line=line_of(source, match.start()),
            extra={"framework": "zeebe-go"},
        )


def _bean_names_for_class(
    class_name: str,
    class_start: int,
    annotations: list[tuple[str, str, int]],
) -> list[str]:
    names = [default_bean_name(class_name), class_name]
    window_start = max(0, class_start - 400)
    for name, args, start in annotations:
        if start < window_start or start > class_start:
            continue
        if name not in BEAN_ANNOTATIONS:
            continue
        explicit = _first_string(args) or _named_or_first(args, "value")
        if explicit:
            names.append(explicit)
        else:
            names.append(default_bean_name(class_name))
    return names


def _owners(ctx: FileContext, index: int) -> list[str]:
    owners = [owner_id(ctx)]
    prefix = ctx.source[:index]
    class_name = _last(CLASS_DECL, prefix)
    method_name = _enclosing_method(ctx, prefix)
    if class_name:
        owners.append(symbol_id(ctx.repo, ctx.relative_path, class_name, str(SymbolKind.CLASS)))
    if method_name and class_name:
        owners.append(
            symbol_id(
                ctx.repo,
                ctx.relative_path,
                f"{class_name}.{method_name}",
                str(SymbolKind.METHOD),
            )
        )
    elif method_name:
        kind = SymbolKind.FUNCTION if ctx.language in {"python", "javascript", "typescript", "tsx", "go"} else SymbolKind.METHOD
        owners.append(symbol_id(ctx.repo, ctx.relative_path, method_name, str(kind)))
    # Preserve order, drop duplicates.
    seen: set[str] = set()
    unique: list[str] = []
    for item in owners:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def _enclosing_method(ctx: FileContext, prefix: str) -> str:
    language = ctx.language
    if language == "python":
        return _last(PY_DEF, prefix)
    if language in {"javascript", "typescript", "tsx"}:
        match = None
        for found in JS_FUNC.finditer(prefix):
            match = found
        if match:
            return match.group("fn") or match.group("asg") or ""
        return ""
    if language == "go":
        return _last(GO_FUNC, prefix)
    if language == "kotlin":
        return _last(KOTLIN_FUN, prefix) or _last(JAVA_METHOD, prefix)
    return _last(JAVA_METHOD, prefix)


def _last(pattern: re.Pattern[str], text: str) -> str:
    match = None
    for found in pattern.finditer(text):
        match = found
    if match is None:
        return ""
    if "name" in match.groupdict() and match.group("name"):
        return match.group("name")
    return match.group(1)


def _first_string(args: str) -> str:
    match = STRING_ARG.search(args or "")
    return match.group(1) if match else ""


def _named_or_first(args: str, key: str) -> str:
    named = re.search(rf"""{key}\s*=\s*[\"']([^\"']+)[\"']""", args or "")
    if named:
        return named.group(1)
    return _first_string(args)
