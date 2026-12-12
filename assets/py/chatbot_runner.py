"""Runs a student's chatbot program for the Week 12 Mini-Chatbot page.

Loaded into Pyodide by assets/js/py-runner-worker.js. It is plain Python, so it can also be
imported and tested with any CPython.

How input() works: the browser cannot pause Python to wait for typing, so every time the student
sends a message the whole program is run again with all messages so far. input() hands them out in
order; when it runs out, the run stops there and the page shows the chat waiting. A fixed random
seed makes each re-run behave the same way.
"""
import ast
import json
import random
import sys
import traceback

FILENAME = 'main.py'
MAX_CHARS = 20000
MAX_EVENTS = 600
EXIT_WORDS = {'bye', 'quit', 'exit', 'goodbye'}
NONSENSE = ('qqzzx', 'vvkkj')


class _NeedInput(BaseException):
    """Raised when the program asks for a message the student has not typed yet.
    A BaseException so that a student's `except Exception:` does not swallow it."""


class _TooMuchOutput(BaseException):
    pass


class _Capture:
    def __init__(self, events):
        self.events, self.chars = events, 0

    def write(self, text):
        if text:
            self.chars += len(text)
            if self.chars > MAX_CHARS or len(self.events) > MAX_EVENTS:
                raise _TooMuchOutput()
            if self.events and self.events[-1]['kind'] == 'out':
                self.events[-1]['text'] += text
            else:
                self.events.append({'kind': 'out', 'text': text})
        return len(text)

    def flush(self):
        pass


def _error_info(exc):
    if isinstance(exc, SyntaxError):          # includes IndentationError and TabError
        return {'type': type(exc).__name__, 'message': exc.msg, 'line': exc.lineno}
    line = None
    for frame in traceback.extract_tb(exc.__traceback__):
        if frame.filename == FILENAME:
            line = frame.lineno
    return {'type': type(exc).__name__, 'message': str(exc), 'line': line}


def run_program(code, inputs, seed=7):
    """Run `code`, feeding `inputs` to input(). Returns {status, events, error, inputs_used}.

    status: 'done' | 'waiting' | 'error' | 'too_much_output'
    events: [{'kind': 'out', 'text'}, {'kind': 'in', 'text', 'prompt'}, {'kind': 'wait', 'prompt'}]
    """
    events, queue = [], list(inputs)
    used = [0]

    def fake_input(prompt=''):
        prompt = str(prompt)
        if used[0] >= len(queue):
            events.append({'kind': 'wait', 'prompt': prompt})
            raise _NeedInput()
        value = queue[used[0]]
        used[0] += 1
        events.append({'kind': 'in', 'text': value, 'prompt': prompt})
        return value

    status, error = 'done', None
    real_stdout, sys.stdout = sys.stdout, _Capture(events)
    random.seed(seed)
    try:
        exec(compile(code, FILENAME, 'exec'), {'__name__': '__main__', 'input': fake_input})
    except _NeedInput:
        status = 'waiting'
    except _TooMuchOutput:
        status = 'too_much_output'
    except SystemExit:
        status = 'done'
    except BaseException as exc:  # noqa: B902 - any failure in student code is reported, not raised
        status, error = 'error', _error_info(exc)
    finally:
        sys.stdout = real_stdout
    return {'status': status, 'events': events, 'error': error, 'inputs_used': used[0]}


def analyse(code):
    """What the program contains, read from Python's own syntax tree (comments never count).
    Returns None when the code does not parse."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return None
    info = {'variables': False, 'loops': False, 'conditionals': False, 'uses_input': False,
            'input_in_loop': False, 'strings': {}, 'used_names': [], 'test_words': []}
    used, words = set(), []

    def is_input(node):
        return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'input'

    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            info['variables'] = True
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        info['strings'][target.id] = node.value.value
        elif isinstance(node, (ast.For, ast.While)):
            info['loops'] = True
            if any(is_input(n) for n in ast.walk(node)):
                info['input_in_loop'] = True
        elif isinstance(node, ast.If):
            info['conditionals'] = True
            words += [n.value for n in ast.walk(node.test) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        if is_input(node):
            info['uses_input'] = True
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            used.add(node.id)
    info['used_names'] = sorted(used)
    info['test_words'] = list(dict.fromkeys(w for w in words if w.strip()))[:8]
    return info


def _replies(result):
    """Everything printed after the student's first message."""
    seen_input, out = False, []
    for event in result['events']:
        if event['kind'] == 'in':
            seen_input = True
        elif seen_input and event['kind'] == 'out':
            out.append(event['text'])
    return ''.join(out).strip()


def check_goals(code):
    """Test the three goals by running the program, not by searching its text."""
    goals = {'name': False, 'reply': False, 'loop': False}
    info = analyse(code)
    if info is None:
        return goals

    # 1. A text variable is stored, used again, and its value shows up in what the program prints.
    opening = run_program(code, [])
    printed = ''.join(e.get('text', '') if e['kind'] == 'out' else e.get('prompt', '') for e in opening['events'])
    goals['name'] = any(value.strip() and name in info['used_names'] and value in printed
                        for name, value in info['strings'].items())

    # 2. With an `if`, different messages get different replies.
    if info['uses_input'] and info['conditionals']:
        probes = [w for w in info['test_words'] if w.lower().strip() not in EXIT_WORDS] + [NONSENSE[0]]
        answers = set()
        for probe in probes:
            result = run_program(code, [probe, probe])
            if result['status'] in ('done', 'waiting') and _replies(result):
                answers.add(_replies(result))
        goals['reply'] = len(answers) >= 2

    # 3. It keeps asking after ordinary messages, and stops after "bye".
    if info['input_in_loop']:
        chatting = run_program(code, [NONSENSE[0], NONSENSE[1], NONSENSE[0]])
        leaving = run_program(code, [NONSENSE[0], NONSENSE[1], 'bye'])
        goals['loop'] = (chatting['status'] == 'waiting' and chatting['inputs_used'] == 3
                         and leaving['status'] == 'done' and leaving['inputs_used'] == 3)
    return goals


def handle(request_json):
    """Entry point for the web worker: JSON in, JSON out.
    op 'run'   -> the run result plus what the program contains
    op 'check' -> which goals the program meets (separate, so a hanging test cannot lose the run)"""
    request = json.loads(request_json)
    if request['op'] == 'check':
        return json.dumps({'goals': check_goals(request['code'])})
    result = run_program(request['code'], request.get('inputs', []))
    result['info'] = analyse(request['code'])
    return json.dumps(result)
