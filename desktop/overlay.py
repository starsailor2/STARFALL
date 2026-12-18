"""Render Freefall's validated drawing vocabulary on a click-through canvas."""
import uuid

PALETTE={'mint':'#63ddb0','teal':'#42c1c5','cyan':'#56c9f4','indigo':'#8a87ef',
         'orange':'#ff6d3a','yellow':'#ffbd2e','gray':'#a4a9b5'}


class Renderer:
    def __init__(self,canvas,window):
        self.canvas,self.window=canvas,window
        self.items={}

    def clear(self):
        for key in list(self.items):self.erase(key)
        self.canvas.delete('all')
        self.window.withdraw()

    def erase(self,key):
        previous=self.items.pop(key,None)
        if previous:
            tag,timer=previous
            self.canvas.delete(tag)
            if timer:
                try:self.window.after_cancel(timer)
                except Exception:pass

    def draw(self,event,screen_width,screen_height):
        c=self.canvas
        verb,a=event['verb'],event.get('args',{})
        if verb=='clear':self.clear();return
        d=event.get('display') or {}
        sw,sh=d.get('width_pt',screen_width),d.get('height_pt',screen_height)
        self.window.geometry(f'{int(sw)}x{int(sh)}{int(d.get("x",0)):+d}{int(d.get("y",0)):+d}')
        sx,sy=sw/event.get('width',1280),sh/event.get('height',720)
        x,y=a.get('x',40)*sx,a.get('y',40)*sy
        if verb=='erase':
            if a.get('id'):self.erase(a['id'])
            else:
                hits=c.find_overlapping(x,y,x+a.get('w',0)*sx,y+a.get('h',0)*sy)
                for item in hits:
                    for key,(tag,_) in list(self.items.items()):
                        if tag in c.gettags(item):self.erase(key)
            return
        key=a.get('id') or uuid.uuid4().hex
        self.erase(key)
        tag='drawing_'+uuid.uuid4().hex
        color=a.get('color','#ff6d3a')
        color=PALETTE.get(color,color)
        if color.startswith('#') and len(color)==9:color=color[:7]
        width=a.get('width',3)*(sx+sy)/2
        common={'tags':tag}
        def label(text,lx=x,ly=y):
            if text:c.create_text(lx,ly,text=text,fill=color,font=('Segoe UI',12,'bold'),anchor='nw',**common)
        if verb=='point':
            c.create_oval(x-17,y-17,x+17,y+17,outline=color,width=4,**common)
        elif verb=='circle':
            radius=a.get('r',30)*(sx+sy)/2
            c.create_oval(x-radius,y-radius,x+radius,y+radius,outline=color,width=width,**common)
        elif verb in ('line','arrow'):
            c.create_line(a.get('x1',0)*sx,a.get('y1',0)*sy,a.get('x2',0)*sx,a.get('y2',0)*sy,
                          fill=color,width=width,arrow='last' if verb=='arrow' else 'none',
                          arrowshape=(12,15,6),**common)
        elif verb in ('highlight','box','ellipse'):
            shape=c.create_oval if verb=='ellipse' else c.create_rectangle
            shape(x,y,x+a.get('w',100)*sx,y+a.get('h',40)*sy,outline=color,width=width,**common)
        elif verb=='stroke':
            points=[v for px,py in a.get('pts',[]) for v in (px*sx,py*sy)]
            if len(points)>=4:c.create_line(*points,fill=color,width=width,smooth=True,capstyle='round',**common)
        elif verb in ('pen','marker'):
            points=[(x,y)]
            for dx,dy in a.get('moves',[]):points.append((points[-1][0]+dx*sx,points[-1][1]+dy*sy))
            previous=(x,y)
            elapsed=0
            speed=a.get('speed',700)*(sx+sy)/2
            for end in points[1:]:
                start=previous
                def segment(start=start,end=end):
                    if key not in self.items:return
                    c.create_line(*start,*end,fill=color,width=width if verb=='pen' else max(12,width),
                                  capstyle='round',stipple='' if verb=='pen' else 'gray50',**common)
                self.window.after(elapsed,segment)
                elapsed+=max(1,int(1000*((end[0]-start[0])**2+(end[1]-start[1])**2)**.5/max(1,speed)))
                previous=end
        elif verb=='step':
            c.create_oval(x-17,y-17,x+17,y+17,fill=color,outline='white',width=1,**common)
            c.create_text(x,y,text=str(a.get('n',1)),fill='white',font=('Segoe UI',13,'bold'),**common)
        elif verb in ('card','answer'):
            text=a.get('text','')
            card_width=min(440,max(180,sw-40))
            if verb=='answer' and 'x' not in a:x=max(20,sw-card_width-30);y=50
            x=min(max(x,10),max(10,sw-card_width-10));y=max(10,min(y,sh-100))
            item=c.create_text(x+17,y+14,text=text,fill='#f0f1f5',font=('Segoe UI',12),
                               width=card_width-34,anchor='nw',**common)
            bounds=c.bbox(item)
            bg=c.create_rectangle(x,y,x+card_width,min(sh-10,bounds[3]+15),fill='#1d2027',outline=color,width=2,**common)
            c.tag_lower(bg,item)
        elif verb in ('label','text'):
            label(a.get('text',''))
        if verb not in ('card','answer','label','text'):
            label(a.get('label',''),x+21,y+19)
        if a.get('icon'):
            icons={'star.fill':'★','checkmark':'✓','checkmark.circle.fill':'✓','arrow.right':'→','info.circle':'ⓘ'}
            label(icons.get(a['icon'],'•'),x-18,y-20)
        if not c.find_withtag(tag):return
        keep=a.get('keep',False)
        timer=None if keep else self.window.after(15000,lambda:self.erase(key))
        self.items[key]=(tag,timer)
        # Match the original client's bounded overlay even on a long session.
        while len(self.items)>24:self.erase(next(iter(self.items)))
        self.window.deiconify()
