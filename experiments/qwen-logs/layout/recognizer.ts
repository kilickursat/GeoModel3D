// Use only the existing, local PP-OCRv6 recognition weights on individual cells.
import {readFileSync,readdirSync} from "node:fs";
import {resolve} from "node:path";
import {parse} from "yaml";
import * as ort from "onnxruntime-node";
import {crop,rotate,recInput,ctcDecode,ctcClasses,type Img} from "../../../src/docread/ocr";
import type {ReadCrop} from "./chart";

export async function recognizer(dir:string){
  const find=(ext:string)=>{
    const matches=readdirSync(dir).filter(k=>k.includes("PP-OCRv6_small_rec_onnx@")&&k.endsWith("--inference."+ext));
    if(matches.length!==1) throw Error("Expected one cached PP-OCRv6 recognition model and dictionary");
    return resolve(dir,matches[0]);
  };
  const classes=ctcClasses(parse(readFileSync(find("yml"),"utf8")).PostProcess.character_dict.map(String));
  const model=await ort.InferenceSession.create(find("onnx"),{executionProviders:["cpu"],intraOpNumThreads:2,interOpNumThreads:1});
  const recognise=async(img:Img)=>{
    const {width,data}=recInput(img);
    const result=await model.run({[model.inputNames[0]]:new ort.Tensor("float32",data,[1,3,48,width])});
    const out=result[model.outputNames[0]];
    if(out.dims[2]!==classes.length)throw Error("OCR dictionary mismatch");
    return ctcDecode(out.data as Float32Array,out.dims[1],out.dims[2],classes);
  };
  function forPage(gray:Uint8Array,width:number,height:number):ReadCrop{
    const data=new Uint8Array(4*gray.length);
    for(let j=0;j<gray.length;j++){
      data[4*j]=data[4*j+1]=data[4*j+2]=gray[j];data[4*j+3]=255;
    }
    return async(box,turn)=>{
      const part=crop({data,width,height},box);
      if(!part)return {text:"",conf:0};
      return recognise(turn?rotate(part,90):part);
    };
  }
  return {forPage,close:()=>model.release()};
}
