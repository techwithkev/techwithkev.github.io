/* Web Worker that runs students' Python for the Week 12 Mini-Chatbot.
 *
 * Python runs here, off the page's main thread, for one reason: if a student writes a loop that
 * never ends, the page can simply terminate this worker and start a new one.
 *
 * It loads Pyodide (real CPython compiled to WebAssembly, about 5.6 MB the first time, then
 * cached by the browser) and the harness in ../py/chatbot_runner.py.
 *
 * Messages in:  { id, request }   request = { op: 'run'|'check', code, inputs }
 * Messages out: { type: 'ready' } | { type: 'load_error', message } | { id, result } | { id, failure }
 */
var PYODIDE_URL = 'https://cdn.jsdelivr.net/pyodide/v0.27.7/full/';

var ready = (async function () {
  importScripts(PYODIDE_URL + 'pyodide.js');
  var py = await loadPyodide({ indexURL: PYODIDE_URL });
  var response = await fetch('../py/chatbot_runner.py');
  if (!response.ok) throw new Error('Could not load chatbot_runner.py (HTTP ' + response.status + ')');
  py.FS.writeFile('/home/pyodide/chatbot_runner.py', await response.text());
  py.runPython('import sys\nsys.path.insert(0, "/home/pyodide")');
  return py.pyimport('chatbot_runner');
})();

ready.then(
  function () { postMessage({ type: 'ready' }); },
  function (error) { postMessage({ type: 'load_error', message: String(error) }); }
);

onmessage = async function (event) {
  var id = event.data.id;
  try {
    var runner = await ready;
    postMessage({ id: id, result: JSON.parse(runner.handle(JSON.stringify(event.data.request))) });
  } catch (error) {
    postMessage({ id: id, failure: String(error) });
  }
};
