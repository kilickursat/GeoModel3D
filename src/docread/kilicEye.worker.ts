// Kilic-Eye reads one document's text into the schema, in this worker, on WebGPU or the WebAssembly CPU backend.
// Downloads come only from the pinned revision of the model repo: the weights, the tokenizer, the system prompt and the
// schema it was trained with. Decoding is constrained to the schema by xgrammar: at every step the tokens that would
// break it are masked, so the answer is always JSON in the schema (valid is not right: the review checks every value).
import {AutoProcessor,LogitsProcessor,LogitsProcessorList,Qwen3_5ForCausalLM,Tensor,TextStreamer,env} from "@huggingface/transformers";
import {GrammarCompiler,GrammarMatcher,TokenizerInfo} from "@mlc-ai/web-xgrammar";
import wasmUrl from "onnxruntime-web/ort-wasm-simd-threaded.asyncify.wasm?url";
import wasmFactoryUrl from "onnxruntime-web/ort-wasm-simd-threaded.asyncify.mjs?url";
import cpuWasmUrl from "onnxruntime-web/ort-wasm-simd-threaded.wasm?url";
import cpuWasmFactoryUrl from "onnxruntime-web/ort-wasm-simd-threaded.mjs?url";
import {requestDocumentGpuAdapter} from "../webgpuAdapter";
import {benchmarkDiagnosticText} from "../coreBenchmarkDiagnostics";
import {benchmarkModelResource} from "../coreBenchmarkTransport";
import {KILIC_EYE_CACHE,KILIC_EYE_MAX_NEW_TOKENS,KILIC_EYE_MODEL,KILIC_EYE_STOP,KILIC_EYE_VOCAB,kilicEyeUserMessage} from "./kilicEye";

export type KilicEyeRequest={document:string};
export type KilicEyeResponse={progress:string}|{done:{text:string;promptTokens:number;newTokens:number;seconds:number;backend:string}}|{error:string};

const config=KILIC_EYE_MODEL;
env.allowLocalModels=false;env.allowRemoteModels=true;env.useFSCache=false;
env.useBrowserCache=true;env.cacheKey=KILIC_EYE_CACHE;env.useWasmCache=false;
env.remotePathTemplate=`{model}/resolve/${config.revision}/`;
env.backends.onnx.wasm!.numThreads=1;env.backends.onnx.wasm!.proxy=false;
const fetchModel=env.fetch;
const pinned=(url:string|URL,options?:RequestInit)=>{
  if(!benchmarkModelResource(url,config.repo,config.revision)||!["GET","HEAD"].includes(options?.method??"GET")||options?.body!=null)
    throw new Error("Only downloads from the pinned Kilic-Eye model revision are supported.");
  return fetchModel(url,{...options,credentials:"omit",referrerPolicy:"no-referrer"});
};
env.fetch=pinned;
const send=(response:KilicEyeResponse)=>self.postMessage(response);
const fileUrl=(name:string)=>`https://huggingface.co/${config.repo}/resolve/${config.revision}/${name}`;
async function text(name:string){
  const r=await pinned(fileUrl(name));
  if(!r.ok)throw new Error(`The pinned Kilic-Eye revision has no ${name} (HTTP ${r.status}).`);
  return r.text();
}

// The schema mask. The matcher's bitmask call is synchronous once the matcher exists (its asynchronous wrapper only
// waits for the WebAssembly module, already loaded by then); Transformers.js calls logits processors synchronously.
type Bitmask={size():number;get(i:number):number;delete():void};
class SchemaMask extends LogitsProcessor{
  constructor(private matcher:GrammarMatcher,private promptLength:number){super()}
  _call(input:bigint[][],logits:Tensor):Tensor{
    const ids=input[0],m=this.matcher as unknown as {handle:{GetNextTokenBitmask(n:number):Bitmask}};
    if(ids.length>this.promptLength&&!this.matcher.isTerminated())this.matcher.acceptToken(Number(ids[ids.length-1]));
    const v=m.handle.GetNextTokenBitmask(KILIC_EYE_VOCAB),words=v.size(),mask=new Int32Array(words);
    for(let i=0;i<words;i++)mask[i]=v.get(i);
    v.delete();
    const s=logits.data as Float32Array;
    for(let t=0;t<s.length;t++)if(((mask[t>>>5]>>>(t&31))&1)===0)s[t]=-Infinity;
    return logits;
  }
}

async function read({document}:KilicEyeRequest){
  const adapter=await requestDocumentGpuAdapter(),useGpu=!!adapter;
  if(useGpu)env.backends.onnx.webgpu!.adapter=adapter as NonNullable<typeof env.backends.onnx.webgpu>["adapter"];
  env.backends.onnx.wasm!.wasmPaths=useGpu?{wasm:wasmUrl,mjs:wasmFactoryUrl}:{wasm:cpuWasmUrl,mjs:cpuWasmFactoryUrl};
  const backend=useGpu?"WebGPU":"WebAssembly CPU";
  send({progress:`Loading ${config.label} locally for ${backend}…`});
  const onFile=(event:{status:string;file?:string})=>{if(event.status==="initiate"&&event.file)send({progress:`Loading ${event.file} for ${backend}…`})};
  const options={revision:config.revision,progress_callback:onFile};
  const [system,schema,processor]=await Promise.all([text("system_prompt.txt"),text("schema.json"),AutoProcessor.from_pretrained(config.repo,options)]);
  const tokenizer=processor.tokenizer!;
  const model=await Qwen3_5ForCausalLM.from_pretrained(config.repo,{...options,dtype:{...config.dtype},device:useGpu?"webgpu":"wasm"});
  let matcher:GrammarMatcher|undefined;
  try{
    send({progress:"Preparing the schema…"});
    const vocab=new Array<string>(KILIC_EYE_VOCAB).fill(""),known=tokenizer.get_vocab() as Map<string,number>|Record<string,number>;
    for(const [token,id] of known instanceof Map?known.entries():Object.entries(known))if(id<KILIC_EYE_VOCAB)vocab[id]=token;
    const info=await TokenizerInfo.createTokenizerInfo(vocab,"BYTE_LEVEL",false,KILIC_EYE_VOCAB,[KILIC_EYE_STOP[0]]);
    const grammar=await (await GrammarCompiler.createGrammarCompiler(info)).compileJSONSchema(schema);
    matcher=await GrammarMatcher.createGrammarMatcher(grammar);
    // Qwen's chat template reads enable_thinking; the option is passed through as the page-suggestion worker does.
    const chatOptions={add_generation_prompt:true,enable_thinking:false};
    const prompt=processor.apply_chat_template([{role:"system",content:system},{role:"user",content:kilicEyeUserMessage(document)}],chatOptions);
    if(typeof prompt!=="string")throw new Error("The Kilic-Eye processor could not prepare the page text.");
    const inputs=await processor(prompt),promptLength=(inputs.input_ids as Tensor).dims[1];
    const processors=new LogitsProcessorList();processors.push(new SchemaMask(matcher,promptLength));
    let written=0;
    const streamer=new TextStreamer(tokenizer,{skip_prompt:true,callback_function:()=>{
      if(++written%40===0)send({progress:`Kilic-Eye · ${backend} · ${written} pieces written…`});
    }});
    const start=performance.now();
    const out=await model.generate({...inputs,do_sample:false,max_new_tokens:KILIC_EYE_MAX_NEW_TOKENS,logits_processor:processors,
      eos_token_id:[...KILIC_EYE_STOP],streamer,return_dict_in_generate:false}) as Tensor;
    const ids=Array.from(out.data as BigInt64Array).slice(promptLength).map(Number);
    for(const input of Object.values(inputs))if(input instanceof Tensor)input.dispose();
    out.dispose();
    return {text:tokenizer.decode(ids,{skip_special_tokens:true}),promptTokens:promptLength,newTokens:ids.length,
      seconds:Math.round((performance.now()-start)/100)/10,backend};
  }finally{matcher?.dispose();await model.dispose()}
}

self.onmessage=async({data}:MessageEvent<KilicEyeRequest>)=>{
  try{send({done:await read(data)})}
  catch(error){send({error:`Kilic-Eye could not finish. ${benchmarkDiagnosticText(error instanceof Error?error.message:String(error),280)}`})}
};
