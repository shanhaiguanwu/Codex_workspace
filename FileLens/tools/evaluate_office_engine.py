"""Evaluate MiniPdf against FileLens synthetic fixtures without changing the app."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import pypdfium2 as pdfium
from pypdfium2 import raw
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from tools.legacy_office import convert_office
OUT=ROOT/'release/build-engine-eval/results'
EXE=ROOT/'release/build-engine-eval/minipdf/minipdf.exe'
CASES=[('layout.doc','季度报告'),('layout.docx','季度报告'),('workbook.xls','项目'),('workbook.xlsx','项目'),('slides.ppt','项目概览'),('slides.pptx','项目概览'),('responsive.docx','默认预览自动排版')]
def inspect(path,prefix):
    doc=pdfium.PdfDocument(path)
    pages=[]
    for n in range(len(doc)):
        page=doc[n]; layer=page.get_textpage()
        text=layer.get_text_range()
        images=len(list(page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE],max_depth=5)))
        bitmap=page.render(scale=1.3)
        image=bitmap.to_pil(); image.save(OUT/f'{prefix}-page-{n+1}.png'); image.close();bitmap.close()
        pages.append({'page':n+1,'text':text,'image_objects':images,'size':page.get_size()})
        layer.close();page.close()
    doc.close()
    return pages

def main():
    global OUT,EXE
    parser=argparse.ArgumentParser()
    parser.add_argument('--engine',choices=['minipdf','onlyoffice','onlyoffice82','community'],default='minipdf')
    args=parser.parse_args()
    engine=args.engine
    OUT=ROOT/f'release/build-engine-eval/{engine}-results'
    EXE=ROOT/f'release/build-engine-eval/{engine}'/('minipdf.exe' if engine=='minipdf' else 'docbuilder.exe')
    if engine=='onlyoffice82': EXE=EXE.parent/'{app}'/'docbuilder.exe'
    if engine=='community': EXE=ROOT/'release/build-engine-eval/community/{app}/converter/x2t.exe'
    OUT.mkdir(parents=True,exist_ok=True)
    results=[]
    for name,expected in CASES:
        source=ROOT/'Assets/test-fixtures/office'/name
        digest=hashlib.sha256(source.read_bytes()).hexdigest()
        target=OUT/(name+'.'+engine+'.pdf')
        started=time.monotonic()
        if engine.startswith('onlyoffice'):
            job=OUT/(name+'.tmp');job.mkdir(exist_ok=True)
            script=OUT/(name+'.docbuilder')
            script.write_text('builder.SetTmpFolder('+json.dumps(job.as_posix())+');\n'+'builder.OpenFile('+json.dumps(source.as_posix())+', \"\");\n'+'builder.SaveFile(\"pdf\", '+json.dumps(target.as_posix())+');\n'+'builder.CloseFile();\n',encoding='utf-8')
            command=[str(EXE),str(script)]
        elif engine=='community':
            config=ET.Element('TaskQueueDataConvert')
            fields={'m_sFileFrom':str(source),'m_sFileTo':str(target),'m_nFormatTo':'513','m_sFontDir':str(ROOT/'release/build-engine-eval/community-font-cache'),'m_sAllFontsPath':str(ROOT/'release/build-engine-eval/community-font-cache/AllFonts.js'),'m_sThemeDir':str(EXE.parent.parent/'editors/sdkjs/slide/themes'),'m_bDontSaveAdditional':'true','m_sJsonParams':json.dumps({'printOptions':{'printType':1}})}
            for key,value in fields.items(): ET.SubElement(config,key).text=value
            task=OUT/(name+'.xml'); ET.ElementTree(config).write(task,encoding='utf-8',xml_declaration=True)
            command=[str(EXE),str(task)]
        else:
            command=[str(EXE),'convert',str(source),'-o',str(target)]
        run=subprocess.run(command,cwd=EXE.parent,capture_output=True,timeout=60,creationflags=subprocess.CREATE_NO_WINDOW)
        item={'fixture':name,'exit_code':run.returncode,'seconds':round(time.monotonic()-started,2),'stderr':run.stderr.decode('utf-8',errors='replace')[-800:]}
        if target.is_file():
            item['candidate']=inspect(target,name+'.'+engine)
            item['copy_text_ok']=expected in ''.join(p['text'] for p in item['candidate'])
            item['watermark_free']=not any(word in ''.join(p['text'] for p in item['candidate']).replace(' ','').replace('\r','').replace('\n','').lower() for word in ('unregisteredversion','evaluationonly'))
        with source.open('rb') as stream: baseline=convert_office(stream,source.suffix[1:])
        item['baseline']=inspect(baseline,name+'.baseline')
        item['source_unchanged']=digest==hashlib.sha256(source.read_bytes()).hexdigest()
        results.append(item)
        (OUT/(engine+'-evaluation.json')).write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({'fixture':name,'exit_code':item['exit_code'],'candidate_pages':len(item.get('candidate',[])),'baseline_pages':len(item['baseline']),'copy_text_ok':item.get('copy_text_ok',False),'image_objects':sum(p['image_objects'] for p in item.get('candidate',[])),'error':item['stderr']},ensure_ascii=True),flush=True)
if __name__=='__main__':main()
