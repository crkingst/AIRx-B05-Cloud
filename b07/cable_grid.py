"""Traditional time-grid guide. Programme gaps remain explicitly unknown."""
import time
from datetime import datetime

STEP = 1800
SLOTS = 4
ROWS = 6

def timeline_cells(programmes, start, end):
    """Clip real schedule intervals to the viewing window and mark gaps."""
    cells = []
    cursor = start
    for p in sorted(programmes or [], key=lambda x: x.get("start", 0)):
        a, b = max(start, cursor, p["start"]), min(end, p["stop"])
        if b <= a:
            continue
        if a > cursor:
            cells.append((cursor, a, "", False))
        cells.append((a, b, str(p.get("title") or "Programme title unavailable"), True))
        cursor = b
    if cursor < end:
        cells.append((cursor, end, "", False))
    return cells

def selected_cell(cells, at):
    return next((i for i, c in enumerate(cells) if c[0] <= at < c[1]), -1)

def show_grid(items, title, metadata, schedules, health, favorites, white):
    """Display a remote-controlled, local-first guide; return a selected action."""
    import xbmcgui
    from smartlibrary import group_id
    from epg_guide import clean_guide_text

    class Guide(xbmcgui.WindowDialog):
        def __init__(self):
            self.row = 0
            self.slot = 0
            self.start = int(time.time() // STEP) * STEP
            self.initial = self.start
            self.result = ("close", None)
            self.controls = []
            self.page = 0
            self.scale_x = self.getWidth() / 1280.0
            self.scale_y = self.getHeight() / 720.0
            self.render()

        def coords(self, x, y, w, h):
            return (int(x*self.scale_x), int(y*self.scale_y),
                    max(1,int(w*self.scale_x)), max(1,int(h*self.scale_y)))

        def panel(self, x, y, w, h, color):
            self.controls.append(xbmcgui.ControlImage(*self.coords(x,y,w,h), white,
                                                      colorDiffuse=color))

        def label(self, x, y, w, h, value, color="FFEAF4FF", font="font13"):
            self.controls.append(xbmcgui.ControlLabel(*self.coords(x,y,w,h), str(value),
                                                      font=font, textColor=color, alignment=4))

        def image(self,x,y,w,h,path):
            self.controls.append(xbmcgui.ControlImage(*self.coords(x,y,w,h), path, aspectRatio=2))

        def render(self):
            if self.controls:
                self.removeControls(self.controls)
            self.controls = []
            self.panel(0,0,1280,720,"FF081524")
            self.label(35,15,450,55,"AIRx  |  CABLE GUIDE","FF39BFFF","font37")
            self.label(550,20,700,45,"POWERED BY KODI    •    "+title,"FFE7B94E")
            self.label(35,82,300,40,"CHANNEL / LAST STATUS","FFE7B94E")
            for slot in range(SLOTS):
                x=338+slot*226
                self.panel(x,82,222,40,"FF143A58")
                self.label(x+10,82,202,40,datetime.fromtimestamp(self.start+slot*STEP).strftime("%I:%M %p").lstrip("0"),"FFEAF4FF")
            self.page = (self.row//ROWS)*ROWS
            block = items[self.page:self.page+ROWS]
            at = self.start+self.slot*STEP
            end = self.start+SLOTS*STEP
            for i,item in enumerate(block):
                y=128+i*82
                key=group_id(item)
                m=metadata(item)
                active=self.page+i==self.row
                self.panel(30,y,302,78,"FF1B4564" if active else "FF102A40")
                self.label(39,y+6,44,32,"%03d"%(self.page+i+1),"FFE7B94E")
                if m.get("logo"):
                    self.image(84,y+10,55,55,m["logo"])
                name=("★ " if key in favorites else "")+m["name"]
                self.label(145,y+4,180,36,name,"FFFFFFFF")
                state=health.get(key,{}).get("state","Not tested")
                if state not in ("Played","Unavailable"):
                    state="Not tested"
                self.label(145,y+40,180,28,state,{"Played":"FF57D996","Unavailable":"FFFF8080","Not tested":"FFE7B94E"}[state])
                cells=timeline_cells(schedules(item),self.start,end)
                chosen=selected_cell(cells,at) if active else -1
                for j,(a,b,name,known) in enumerate(cells):
                    left=338+int(904*(a-self.start)/(end-self.start))
                    right=338+int(904*(b-self.start)/(end-self.start))
                    w=max(1,right-left-3)
                    focus=j==chosen
                    self.panel(left,y,w,78,"FFE7B94E" if focus else "FF183A51" if known else "FF112639")
                    if w>45:
                        label=clean_guide_text(name) if known else "Schedule unavailable"
                        if not known and len(cells)==1:
                            meta=" • ".join(v for v in (m.get("network"),m.get("genre"),m.get("location") or m.get("country")) if v)
                            label=(meta+"  |  " if meta else "")+"Schedule unavailable"
                        self.label(left+8,y+4,max(1,w-16),70,label,"FF081524" if focus else "FFEAF4FF")
            if not block:
                self.label(40,200,1190,70,"No channels in this view. Press Menu to change view.","FFE7B94E","font23_narrow")
            self.label(35,630,1205,34,"▲ ▼ Channels     ◀ ▶ Time     OK Watch     INFO Details     MENU Views / Refresh     BACK Exit","FFE7B94E")
            self.label(35,665,1205,30,"Channel metadata is always local; programme times appear only when supplied.  "+str(len(items))+" channels","FF9BB8CC")
            self.addControls(self.controls)

        def onAction(self, action):
            a=action.getId()
            if a in (9,10,92):
                self.close()
                return
            if a in (7,11,117):
                if a==117:
                    self.result=("menu",self.row if items else None)
                elif items:
                    self.result=("watch" if a==7 else "details",self.row)
                else:
                    return
                self.close()
                return
            if a in (3,4,5,6) and items:
                delta={3:-1,4:1,5:-ROWS,6:ROWS}[a]
                self.row=max(0,min(len(items)-1,self.row+delta))
            elif a in (1,2):
                self.slot+=-1 if a==1 else 1
                if self.slot<0:
                    self.start=max(self.initial,self.start-STEP*SLOTS)
                    self.slot=SLOTS-1 if self.start>self.initial else 0
                elif self.slot>=SLOTS:
                    self.start=min(self.initial+24*3600,self.start+STEP*SLOTS)
                    self.slot=0
            else:
                return
            self.render()

    dialog=Guide()
    dialog.doModal()
    return dialog.result
