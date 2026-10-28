"""Reconstruct responsive reading blocks from positioned text and visible figures."""
import math
import re
import statistics


def pdf_figures(page, bitmap):
    from pypdfium2 import raw
    convert=bitmap.get_posconv(page)
    figures=[]
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE],max_depth=1):
        left,bottom,right,top=obj.get_bounds()
        points=[convert.to_bitmap(x,y) for x,y in ((left,bottom),(left,top),(right,bottom),(right,top))]
        xs,ys=[p[0]/bitmap.width for p in points],[p[1]/bitmap.height for p in points]
        x,y=max(0,min(xs)),max(0,min(ys)); r,b=min(1,max(xs)),min(1,max(ys))
        if r>x and b>y and (r-x)*(b-y)<.75:
            figures.append([x,y,r-x,b-y])
    return figures[:24]


def detected_figures(image, spans):
    try:
        import cv2
        import numpy as np
    except ImportError:
        return []
    sample=image.convert("RGB")
    sample.thumbnail((800,800))
    width,height=sample.size
    pixels=np.asarray(sample)
    gray=cv2.cvtColor(pixels,cv2.COLOR_RGB2GRAY)
    mask=(gray<235).astype(np.uint8)*255
    for span in spans:
        x,y,w,h=span["box"]
        left,top=max(0,int(x*width)-3),max(0,int(y*height)-3)
        right,bottom=min(width,int((x+w)*width)+4),min(height,int((y+h)*height)+4)
        mask[top:bottom,left:right]=0
    closed=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((9,9),np.uint8))
    contours,_=cv2.findContours(closed,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    boxes=[]
    for contour in contours:
        x,y,w,h=cv2.boundingRect(contour)
        if w*h<width*height*.002 or w<20 or h<15: continue
        density=np.count_nonzero(mask[y:y+h,x:x+w])/(w*h)
        if density<.08: continue
        inside=sum(x<=s["box"][0]*width<=x+w and y<=s["box"][1]*height<=y+h for s in spans)
        if inside>=6 and density<.22: continue
        boxes.append([x,y,x+w,y+h])
    # Join nearby parts of a chart instead of separating its individual bars.
    changed=True
    while changed:
        changed=False
        for i,a in enumerate(boxes):
            for j in range(i+1,len(boxes)):
                b=boxes[j]
                overlap=min(a[3],b[3])-max(a[1],b[1])
                gap=max(0,max(a[0],b[0])-min(a[2],b[2]))
                if overlap>min(a[3]-a[1],b[3]-b[1])*.5 and gap<width*.15:
                    boxes[i]=[min(a[0],b[0]),min(a[1],b[1]),max(a[2],b[2]),max(a[3],b[3])]
                    boxes.pop(j);changed=True;break
            if changed:break
    return [[max(0,x-3)/width,max(0,y-3)/height,min(width-x+3,r-x+6)/width,min(height-y+3,b-y+6)/height]
            for x,y,r,b in boxes if (r-x)*(b-y)>width*height*.015][:24]


def build_blocks(image, spans, figures=None, ocr=False):
    if not spans:return []
    width,height=image.size
    figures=list(figures or [])
    for box in detected_figures(image,spans):
        x,y,w,h=box
        if not any(x+w/2>=a and x+w/2<=a+c and y+h/2>=b and y+h/2<=b+d for a,b,c,d in figures):
            figures.append(box)
    # Avoid treating a whole scanned page as an illustration beside its OCR text.
    figures=[b for b in figures if b[2]*b[3]<.85][:24]
    glyphs=[]
    for span in spans:
        x,y,w,h=span["box"]
        if not ocr and any(a<=x+w/2<=a+c and b<=y+h/2<=b+d for a,b,c,d in figures):continue
        glyphs.append(span)
    if not glyphs:return [{"kind":"image","box":box} for box in figures]
    def em(span):
        cjk=any("\u3400"<=c<= "\u9fff" for c in span["text"])
        return span["box"][3]*height/(1 if ocr else .9 if cjk else .7)
    normal=statistics.median(em(s) for s in glyphs if any(c.isalnum() for c in s["text"])) if any(any(c.isalnum() for c in s["text"]) for s in glyphs) else 16
    lines=[]
    for span in sorted(glyphs,key=lambda s:(s["box"][1],s["box"][0])):
        x,y,w,h=span["box"]; center=(y+h/2)*height
        if not lines or abs(center-lines[-1][0])>max(h*height,lines[-1][1])*.55:
            lines.append([center,h*height,[span]])
        else:
            line=lines[-1]
            top=min(line[0]-line[1]/2,y*height)
            bottom=max(line[0]+line[1]/2,(y+h)*height)
            line[0]=(top+bottom)/2;line[1]=bottom-top;line[2].append(span)
    events=[(box[1],{"kind":"image","box":box}) for box in figures]
    for center,line_height,items in lines:
        items.sort(key=lambda s:s["box"][0])
        cells=[""]; columns=[items[0]["box"][0]]; previous=None
        for span in items:
            x,y,w,h=span["box"]
            gap=(x-previous)*width if previous is not None else 0
            if previous is not None and gap>line_height*1.8:cells.append("");columns.append(x)
            elif cells[-1] and span.get("before","").strip()=="" and span.get("before"):
                cells[-1]+=" "
            cells[-1]+=span["text"]
            previous=x+w
        cells=[re.sub(r"\s+([，。；、！？：）》】])",r"\1",c.strip()) for c in cells]
        cells=[re.sub(r"([，。；、！？：（《【])\s+(?=[\u3400-\u9fff])",r"\1",c) for c in cells]
        cells=[re.sub(r"(?<=[\u3400-\u9fff]) +(?=[\u3400-\u9fff])","",c) for c in cells]
        if len(cells)>1:
            block={"kind":"table","rows":[cells],"columns":columns}
        else:
            sizes=[em(s) for s in items if any(c.isalnum() for c in s["text"])]
            ratio=(statistics.median(sizes) if sizes else normal)/max(normal,1)
            block={"kind":"heading" if ratio>1.35 else "paragraph","text":cells[0],"size":min(34,max(11,round(11*ratio)))}
        block["x"]=min(s["box"][0] for s in items)
        block["right"]=max(s["box"][0]+s["box"][2] for s in items)
        block["y"]=min(s["box"][1] for s in items)
        block["bottom"]=max(s["box"][1]+s["box"][3] for s in items)
        events.append((block["y"],block))
    ordered=sorted(events,key=lambda item:item[0])
    gaps=[b[1]["y"]-a[1]["bottom"] for a,b in zip(ordered,ordered[1:]) if a[1]["kind"]==b[1]["kind"]=="paragraph" and 0<b[1]["y"]-a[1]["bottom"]<.05]
    join_gap=min(normal/height*1.4,statistics.median(gaps)*1.4) if gaps else normal/height*.9
    blocks=[]
    for _,block in ordered:
        previous=blocks[-1] if blocks else None
        if block["kind"]=="table" and previous and previous["kind"]=="table" and block["y"]-previous["bottom"]<normal/height*2.5:
            previous["rows"].extend(block["rows"]);previous["bottom"]=block["bottom"];previous["right"]=max(previous["right"],block["right"])
        elif block["kind"]=="paragraph" and previous and previous["kind"]=="table" and block["y"]-previous["bottom"]<normal/height*1.2:
            anchors=previous["columns"]
            column=max([i for i,a in enumerate(anchors) if a<=block["x"]+normal/width*.4] or [0])
            right=anchors[column+1] if column+1<len(anchors) else previous["right"]+normal/width
            if block["right"]<=right+normal/width*.3 and column<len(previous["rows"][-1]):
                previous["rows"][-1][column]+=block["text"];previous["bottom"]=block["bottom"]
            else:blocks.append(block)
        elif block["kind"]=="paragraph" and previous and previous["kind"]=="paragraph" and block["y"]-previous["bottom"]<join_gap and abs(block["size"]-previous["size"])<=2:
            a,b=previous["text"],block["text"]
            separator="" if a and b and "\u3400"<=a[-1]<= "\u9fff" and "\u3400"<=b[0]<= "\u9fff" else " "
            previous["text"]+=separator+b;previous["bottom"]=block["bottom"]
        else:blocks.append(block)
    return blocks[:500]
