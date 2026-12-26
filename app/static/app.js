const chat = document.getElementById('chat');
const form = document.getElementById('composer');
const input = document.getElementById('input');
const sendBtn = document.getElementById('send');
const employeeSelect = document.getElementById('employee');
const speakToggle = document.getElementById('speak');
const micBtn = document.getElementById('mic');
const statusEl = document.getElementById('status');
const footnote = document.getElementById('footnote');

let busy = false;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function addUser(text, channel) {
  const wrap = el('article', 'msg user');
  const bubble = el('div', 'bubble');
  bubble.appendChild(el('p', null, text));
  if (channel === 'voice') bubble.appendChild(el('p', 'hint', 'asked by voice'));
  wrap.appendChild(bubble);
  chat.appendChild(wrap);
  chat.scrollIntoView({ block: 'end', behavior: 'smooth' });
}

function thinking() {
  const wrap = el('article', 'msg agent');
  const bubble = el('div', 'bubble thinking');
  bubble.innerHTML = '<span></span><span></span><span></span>';
  wrap.appendChild(bubble);
  chat.appendChild(wrap);
  return wrap;
}

function describeEvent(event) {
  if (event.stage === 'guardrail' && event.name === 'prompt_injection') {
    const rules = (event.signals || []).map((s) => s.rule).join(', ');
    return `prompt injection check: score ${event.score}${rules ? ' (' + rules + ')' : ''}`;
  }
  if (event.stage === 'guardrail' && event.name === 'scope') {
    return `scope check: ${event.in_scope ? 'in scope' : 'refused'} - ${event.reason}`;
  }
  if (event.stage === 'guardrail' && event.name === 'authorisation') {
    return `authorisation: ${event.allowed ? 'allowed' : 'blocked'} - ${event.reason}`;
  }
  if (event.stage === 'guardrail' && event.name === 'output') {
    const issues = (event.issues || []).join(', ');
    return `output check: ${issues || 'clean'}`;
  }
  if (event.stage === 'guardrail' && event.name === 'untrusted_instruction') {
    return `retrieved text contained an instruction and was stripped (${event.citation})`;
  }
  if (event.stage === 'planner') {
    return `route: ${event.route}`;
  }
  if (event.stage === 'rag') {
    const top = (event.top || [])[0];
    return `retrieval: ${event.ms} ms${top ? ', best ' + top.citation + ' (' + top.dense + ')' : ''}`;
  }
  if (event.stage === 'mcp') {
    return `${event.name}: ${event.ms} ms${event.error ? ' (error: ' + event.error + ')' : ''}`;
  }
  if (event.stage === 'intake') {
    return `intake: ${event.ms} ms`;
  }
  return `${event.stage}: ${event.name}`;
}

function addAgent(result) {
  const wrap = el('article', 'msg agent');
  const bubble = el('div', 'bubble');
  const answer = el('p', null, result.answer || '(no answer)');
  bubble.appendChild(answer);

  if (result.citations && result.citations.length) {
    const cites = el('div', 'cites');
    result.citations.forEach((citation) => {
      const label = citation.kind === 'policy'
        ? `${citation.doc_id} ${citation.section} - ${citation.heading}`
        : `${citation.source}`;
      cites.appendChild(el('span', 'chip ' + (citation.kind === 'policy' ? '' : 'record'), label));
    });
    bubble.appendChild(cites);
  }

  const flags = result.output_checks && result.output_checks.issues;
  if (flags && flags.length) {
    bubble.appendChild(el('span', 'flag', 'output guard: ' + flags.join(', ')));
  }

  const trace = el('details', 'trace');
  trace.appendChild(el('summary', null, `trace - ${result.route}, ${result.latency_ms} ms`));
  const list = el('ol');
  (result.events || []).forEach((event) => {
    const item = el('li', null, describeEvent(event));
    list.appendChild(item);
  });
  (result.tool_calls || []).forEach((call) => {
    list.appendChild(el('li', null,
      `tool ${call.tool}(${JSON.stringify(call.arguments)}) ${call.ms} ms${call.error ? ' error: ' + call.error : ''}`));
  });
  trace.appendChild(list);
  bubble.appendChild(trace);

  wrap.appendChild(bubble);
  chat.appendChild(wrap);
  chat.scrollIntoView({ block: 'end', behavior: 'smooth' });
  return result.answer;
}

function speak(text) {
  if (!speakToggle.checked || !('speechSynthesis' in window)) return;
  const clean = String(text || '')
    .replace(/Source:.*$/gm, '')
    .replace(/Also relevant:.*$/gm, '')
    .replace(/^-\s*/gm, '')
    .replace(/\s+/g, ' ')
    .slice(0, 700);
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(clean);
  const voices = window.speechSynthesis.getVoices();
  const indian = voices.find((v) => /en[-_]IN/i.test(v.lang));
  utterance.voice = indian || voices.find((v) => /^en/i.test(v.lang)) || null;
  utterance.rate = 1.02;
  window.speechSynthesis.speak(utterance);
}

async function ask(text, channel = 'text') {
  if (busy || !text.trim()) return;
  busy = true;
  sendBtn.disabled = true;
  addUser(text, channel);
  input.value = '';
  const placeholder = thinking();
  try {
    const response = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ employee_id: employeeSelect.value, message: text, channel }),
    });
    const data = await response.json();
    placeholder.remove();
    if (!response.ok) {
      addAgent({ answer: data.detail || 'Something went wrong. Try again.', route: 'error', latency_ms: 0, events: [] });
      return;
    }
    const answer = addAgent(data);
    if (channel === 'voice') speak(answer);
  } catch (error) {
    placeholder.remove();
    addAgent({ answer: 'I could not reach the server. Check the connection and try again.', route: 'error', latency_ms: 0, events: [] });
  } finally {
    busy = false;
    sendBtn.disabled = false;
    input.focus();
  }
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  ask(input.value, 'text');
});

document.querySelectorAll('#samples li').forEach((item) => {
  item.addEventListener('click', () => ask(item.dataset.q, 'text'));
});

// ---------------------------------------------------------------- voice input
const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let recognition = null;

if (!SpeechRecognition) {
  micBtn.disabled = true;
  micBtn.title = 'Voice input needs Chrome or Edge';
  footnote.textContent = 'This browser has no speech recognition. Type your question, or open the demo in Chrome or Edge to use voice.';
} else {
  recognition = new SpeechRecognition();
  recognition.lang = 'en-IN';
  recognition.interimResults = true;
  recognition.continuous = false;
  recognition.maxAlternatives = 1;

  let finalText = '';

  recognition.onstart = () => {
    finalText = '';
    micBtn.classList.add('listening');
    input.placeholder = 'Listening...';
  };

  recognition.onresult = (event) => {
    let interim = '';
    for (let i = event.resultIndex; i < event.results.length; i += 1) {
      const transcript = event.results[i][0].transcript;
      if (event.results[i].isFinal) finalText += transcript;
      else interim += transcript;
    }
    input.value = (finalText + interim).trim();
  };

  recognition.onerror = (event) => {
    micBtn.classList.remove('listening');
    input.placeholder = 'Ask about a policy, your leave balance, a device or a ticket';
    if (event.error === 'not-allowed' || event.error === 'service-not-allowed') {
      footnote.textContent = 'Microphone access was blocked. Allow the microphone for this site and try again.';
    }
  };

  recognition.onend = () => {
    micBtn.classList.remove('listening');
    input.placeholder = 'Ask about a policy, your leave balance, a device or a ticket';
    const spoken = finalText.trim();
    if (spoken) ask(spoken, 'voice');
  };

  micBtn.addEventListener('click', () => {
    if (micBtn.classList.contains('listening')) {
      recognition.stop();
      return;
    }
    window.speechSynthesis && window.speechSynthesis.cancel();
    try {
      recognition.start();
    } catch (error) {
      micBtn.classList.remove('listening');
    }
  });
}

// ----------------------------------------------------------------- bootstrap
async function boot() {
  try {
    const [employees, health] = await Promise.all([
      fetch('/api/employees').then((r) => r.json()),
      fetch('/api/health').then((r) => r.json()),
    ]);
    employeeSelect.innerHTML = '';
    (employees.employees || []).forEach((employee) => {
      const option = document.createElement('option');
      option.value = employee.employee_id;
      option.textContent = `${employee.employee_id} - ${employee.full_name} (${employee.department})`;
      employeeSelect.appendChild(option);
    });
    employeeSelect.value = 'E102';
    statusEl.textContent = [
      `retrieval: ${health.retrieval.backend}, ${health.retrieval.chunks} policy sections`,
      `mcp tools: ${health.mcp.tools.length}, postgres ${health.mcp.postgres ? 'ok' : 'down'}`,
      `llm: ${health.llm}`,
    ].join('\n');
  } catch (error) {
    statusEl.textContent = 'could not reach the server';
  }
}

boot();
input.focus();
