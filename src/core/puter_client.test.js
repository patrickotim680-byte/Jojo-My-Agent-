// puter_client.js was flagged in CLAUDE.md as one of the untested modules
// (provider fallback chain). These cover the streaming addition specifically
// — sendMessageStream()/runChainStream() — via the same public interface
// every other caller uses (PuterAI → getGenerativeModel → startChat), with
// global.fetch mocked so no real network or API key is needed.
//
// Each test fully resets provider env vars first since configuredProviders()
// in puter_client.js reads them fresh on every call — leaking state between
// tests would make the "no provider configured" tests flaky.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { PuterAI } from './puter_client.js';

function resetProviderEnv() {
  delete process.env.GEMINI_API_KEY;
  delete process.env.NVIDIA_API_KEY;
  delete process.env.PUTER_AUTH_TOKEN;
  delete process.env.OPENAI_API_KEY;
  delete process.env.PROVIDER_ORDER;
}

function sseFrame(delta) {
  return `data: ${JSON.stringify({ choices: [{ delta }] })}\n\n`;
}

function fakeSseFetch(frames) {
  const encoder = new TextEncoder();
  return async () => {
    let i = 0;
    const stream = new ReadableStream({
      pull(controller) {
        if (i < frames.length) controller.enqueue(encoder.encode(frames[i++]));
        else controller.close();
      },
    });
    return new Response(stream, { status: 200 });
  };
}

function newChatViaOpenAI() {
  const model = new PuterAI().getGenerativeModel({
    model: 'gpt-4o-mini',
    tools: [{ functionDeclarations: [] }],
    generationConfig: {},
  });
  return model.startChat({ history: [] });
}

test('sendMessageStream: forwards text deltas and aggregates the final text', async (t) => {
  resetProviderEnv();
  process.env.PROVIDER_ORDER = 'openai';
  process.env.OPENAI_API_KEY = 'fake-key';
  t.mock.method(global, 'fetch', fakeSseFetch([
    sseFrame({ content: 'Hel' }),
    sseFrame({ content: 'lo, ' }),
    sseFrame({ content: 'world!' }),
    'data: [DONE]\n\n',
  ]));

  let streamed = '';
  let tokenEvents = 0;
  const chat = newChatViaOpenAI();
  const result = await chat.sendMessageStream('hi', (delta) => { streamed += delta; tokenEvents++; });

  assert.equal(streamed, 'Hello, world!');
  assert.equal(tokenEvents, 3);
  assert.equal(result.response.text(), 'Hello, world!');
  assert.equal(result.response.functionCalls(), undefined);
});

test('sendMessageStream: reassembles a tool call streamed across multiple deltas', async (t) => {
  resetProviderEnv();
  process.env.PROVIDER_ORDER = 'openai';
  process.env.OPENAI_API_KEY = 'fake-key';
  t.mock.method(global, 'fetch', fakeSseFetch([
    sseFrame({ tool_calls: [{ index: 0, id: 'call_1', function: { name: 'get_', arguments: '' } }] }),
    sseFrame({ tool_calls: [{ index: 0, function: { name: 'weather', arguments: '{"city":' } }] }),
    sseFrame({ tool_calls: [{ index: 0, function: { arguments: '"Kampala"}' } }] }),
    'data: [DONE]\n\n',
  ]));

  let streamed = '';
  const chat = newChatViaOpenAI();
  const result = await chat.sendMessageStream('weather in kampala?', (delta) => { streamed += delta; });

  assert.equal(streamed, ''); // a pure tool-call turn carries no text deltas
  const calls = result.response.functionCalls();
  assert.equal(calls?.length, 1);
  assert.equal(calls[0].name, 'get_weather');
  assert.deepEqual(calls[0].args, { city: 'Kampala' });
});

test('sendMessageStream: a mid-stream failure after partial output fails hard instead of silently failing over', async (t) => {
  resetProviderEnv();
  process.env.PROVIDER_ORDER = 'openai,nvidia';
  process.env.OPENAI_API_KEY = 'fake-key';
  process.env.NVIDIA_API_KEY = 'fake-key-2';

  const encoder = new TextEncoder();
  let fetchCalls = 0;
  t.mock.method(global, 'fetch', async () => {
    fetchCalls++;
    const stream = new ReadableStream({
      start(controller) { controller.enqueue(encoder.encode(sseFrame({ content: 'Partial answer before ' }))); },
      pull(controller) { controller.error(new Error('ECONNRESET simulated mid-stream drop')); },
    });
    return new Response(stream, { status: 200 });
  });

  let streamed = '';
  const chat = newChatViaOpenAI();
  await assert.rejects(
    () => chat.sendMessageStream('hi', (delta) => { streamed += delta; }),
    /failed mid-stream after emitting partial output/
  );
  assert.equal(streamed, 'Partial answer before ');
  // Exactly one fetch — must NOT have tried nvidia after openai already
  // streamed partial text to the caller (would duplicate/corrupt output).
  assert.equal(fetchCalls, 1);
});

test('sendMessage (non-streaming) is unaffected: no stream:true, plain response parsed as before', async (t) => {
  resetProviderEnv();
  process.env.PROVIDER_ORDER = 'openai';
  process.env.OPENAI_API_KEY = 'fake-key';
  t.mock.method(global, 'fetch', async (url, opts) => {
    const body = JSON.parse(opts.body);
    assert.equal(body.stream, undefined, 'non-streaming request must not set stream:true');
    return new Response(JSON.stringify({ choices: [{ message: { content: 'plain reply' } }] }), { status: 200 });
  });

  const chat = newChatViaOpenAI();
  const result = await chat.sendMessage('hi');
  assert.equal(result.response.text(), 'plain reply');
});

test('runChainStream: throws its "no provider configured" error before ever calling fetch', async (t) => {
  resetProviderEnv();
  t.mock.method(global, 'fetch', async () => { throw new Error('fetch must not be called'); });

  const chat = newChatViaOpenAI();
  await assert.rejects(() => chat.sendMessageStream('hi', () => {}), /No provider configured/);
});
