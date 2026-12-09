// Kilic-Eye in Transformers.js with a JSON-schema mask from xgrammar's WebAssembly build: the same libraries and
// versions as the GeoModel3D app, run in Node on Modal against the exported 4-bit ONNX folder.
//   node check.mjs <onnx folder> <schema.json> <system_prompt.txt> <cases.json>
// cases.json: [{"id":..., "document": page text}] -> prints one JSON line per case with the answer and timings.
import fs from "node:fs";
import path from "node:path";
import {AutoTokenizer, Qwen3_5ForCausalLM, LogitsProcessor, LogitsProcessorList, env} from "@huggingface/transformers";
import {createRequire} from "node:module";
// web-xgrammar's file is a UMD bundle (CommonJS exports) in a package marked "type": "module": Node only loads it as
// CommonJS, so a .cjs copy is required (a bundler such as Vite treats it as CommonJS by itself).
const xgrFile = path.join(path.dirname(new URL(import.meta.url).pathname), "node_modules/@mlc-ai/web-xgrammar/lib/index.js");
fs.copyFileSync(xgrFile, xgrFile.replace(/index\.js$/, "index.cjs"));
const xgr = createRequire(import.meta.url)(xgrFile.replace(/index\.js$/, "index.cjs"));

const [dir, schemaPath, systemPath, casesPath] = process.argv.slice(2);
env.allowRemoteModels = false; env.allowLocalModels = true; env.localModelPath = path.dirname(dir) + "/";
const repo = path.basename(dir);
const INTRO = "Document text (from the PDF's text or OCR; each line placed where it is on the page)";
const STOP = [248046, 248044];

// The token strings in id order, as xgrammar needs them (byte-level BPE, padded to the model's vocabulary size).
function encodedVocab(tokenizerJson, size) {
  const t = JSON.parse(fs.readFileSync(tokenizerJson, "utf8"));
  const out = new Array(size).fill("");
  for (const [tok, id] of Object.entries(t.model.vocab)) out[id] = tok;
  for (const a of t.added_tokens ?? []) out[a.id] = a.content;
  return out;
}

// The schema mask: accept the previous token, then allow only tokens that keep the output inside the schema. The
// matcher's bitmask call is synchronous once the matcher exists; Transformers.js calls logits processors synchronously.
class SchemaMask extends LogitsProcessor {
  constructor(matcher, vocabSize, promptLength) { super(); this.m = matcher; this.n = vocabSize; this.p = promptLength; }
  _call(inputIds, logits) {
    const ids = inputIds[0];
    if (ids.length > this.p && !this.m.isTerminated()) this.m.acceptToken(Number(ids[ids.length - 1]));
    const v = this.m.handle.GetNextTokenBitmask(this.n);
    const words = v.size(), mask = new Int32Array(words);
    for (let i = 0; i < words; i++) mask[i] = v.get(i);
    v.delete();
    const s = logits.data;
    for (let t = 0; t < s.length; t++) if (((mask[t >>> 5] >>> (t & 31)) & 1) === 0) s[t] = -Infinity;
    return logits;
  }
}

const t0 = Date.now();
const tokenizer = await AutoTokenizer.from_pretrained(repo);
const model = await Qwen3_5ForCausalLM.from_pretrained(repo, {dtype: {embed_tokens: "q4", decoder_model_merged: "q4"}, device: "cpu"});
const VOCAB = 248320;
// The app's worker builds the list from the loaded tokenizer (get_vocab); check it against tokenizer.json itself.
function vocabFromTokenizer(tok, size) {
  const v = tok.get_vocab(), out = new Array(size).fill("");
  for (const [t, id] of (v instanceof Map ? v.entries() : Object.entries(v))) if (id < size) out[id] = t;
  return out;
}
const fromTokenizer = vocabFromTokenizer(tokenizer, VOCAB), fromJson = encodedVocab(path.join(dir, "tokenizer.json"), VOCAB);
const mismatches = fromTokenizer.reduce((n, t, i) => n + (t !== fromJson[i] ? 1 : 0), 0);
console.error(JSON.stringify({vocab_from_get_vocab: fromTokenizer.filter(Boolean).length, vocab_mismatches_vs_tokenizer_json: mismatches}));
const info = await xgr.TokenizerInfo.createTokenizerInfo(fromTokenizer, "BYTE_LEVEL", false, VOCAB, [248046]);
const compiler = await xgr.GrammarCompiler.createGrammarCompiler(info);
const grammar = await compiler.compileJSONSchema(fs.readFileSync(schemaPath, "utf8"));
console.error(JSON.stringify({loaded_s: (Date.now() - t0) / 1000}));
const system = fs.readFileSync(systemPath, "utf8");
for (const c of JSON.parse(fs.readFileSync(casesPath, "utf8"))) {
  const prompt = tokenizer.apply_chat_template(
    [{role: "system", content: system}, {role: "user", content: `${INTRO}:\n\n${c.document}\n\nReturn the boreholes as JSON.`}],
    {add_generation_prompt: true, enable_thinking: false, tokenize: false});
  const inputs = tokenizer(prompt);
  const promptLength = inputs.input_ids.dims[1];
  const matcher = await xgr.GrammarMatcher.createGrammarMatcher(grammar);
  const processors = new LogitsProcessorList(); processors.push(new SchemaMask(matcher, VOCAB, promptLength));
  const t1 = Date.now();
  const out = await model.generate({...inputs, do_sample: false, max_new_tokens: 3000, logits_processor: processors, eos_token_id: STOP});
  const ids = Array.from(out.data).slice(promptLength).map(Number);
  const text = tokenizer.decode(ids, {skip_special_tokens: true});
  let ok = true; try { JSON.parse(text); } catch { ok = false; }
  console.log(JSON.stringify({id: c.id, prompt_tokens: promptLength, new_tokens: ids.length, seconds: (Date.now() - t1) / 1000, valid_json: ok, text}));
  matcher.dispose();
}
