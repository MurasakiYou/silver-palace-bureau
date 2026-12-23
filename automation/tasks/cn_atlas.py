"""Read the game's visible compass and a small ring of street detail. No input."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

import cv2 as cv
import numpy as np

HERE = Path(__file__).resolve().parent
cv.setNumThreads(2)
cv.ocl.setUseOpenCL(False)
CENTER = 98
SCALE = 1.37
DIMS = (196, 196)
LEVEL = .25


def region(w, h):
    # The minimap is anchored to the top left of the client, in 1080p UI units.
    k = min(w / 1920., h / 1080.)
    cx, cy, r = round(189*k), round(142*k), round(CENTER*k)
    return cx - r, cy - r, 2*r, 2*r


def resize_roi(pic):
    size = pic.shape[1]
    return cv.resize(pic, DIMS, interpolation=cv.INTER_AREA if size > DIMS[0] else cv.INTER_LINEAR)


def crop(pic):
    x,y,w,h = region(pic.shape[1],pic.shape[0])
    return resize_roi(pic[y:y+h,x:x+w])


def gray(bgr):
    return cv.cvtColor(bgr, cv.COLOR_BGR2GRAY)


theta = np.arange(720) * np.pi / 360
radii = np.arange(72, 87)[:, None]
AX = (98.5 + np.sin(theta)*radii).astype(np.float32)
AY = (98 - np.cos(theta)*radii).astype(np.float32)
rr = np.hypot(*np.ogrid[-98:98,-98:98])
MASK = ((rr >= 17) & (rr <= 72)).astype(np.uint8)


def compass(image):
    ring = cv.remap(image, AX, AY, cv.INTER_LINEAR).astype(np.float32)
    body = ring[2:12].mean(0)
    # Integrate both edges of each compass glyph, instead of locking on a stroke.
    def box(a, k):
        return cv.blur(np.tile(a,3).reshape(1,-1),(k,1)).ravel()[a.size:2*a.size]
    inner=box(body,17)
    rim=box(body,7)
    diff=.5*(np.roll(rim,14)+np.roll(rim,-14))-inner
    signal=diff.reshape(4,-1).mean(0)
    i=int(signal.argmax())
    cross=i+np.arange(4)*180
    if signal[i]<14 or (diff[cross]>6).sum()<2 or np.median(inner[cross])>98:
        return None
    return i*.5


def weights(pic):
    b,g,r = cv.split(pic)
    # Discount map annotations, objectives and the central player arrow.
    icons = (((b>149) & (g>130)) | ((g>202) & (r>203))).astype(np.uint8)
    keep = MASK & (1 - cv.dilate(icons, np.ones((7,7), np.uint8)))
    if np.count_nonzero(keep) < 7200:
        # Pale stone on the western blocks is as bright as a HUD symbol. Only
        # discard luminous whites and saturated icon blues on those streets.
        bright = (((b>182)&(g>172)&(r>174)) | ((b>154)&(b.astype(np.int16)-r>38))).astype(np.uint8)
        keep=MASK & (1-cv.dilate(bright, np.ones((5,5),np.uint8)))
    if np.count_nonzero(keep) < 5700:
        return None
    return keep


def make_template(img, mask, angle, scale, size, fast):
    side = size*2
    T = cv.getRotationMatrix2D((98,98), float(angle), scale)
    T[:, 2] += size-98
    pic = cv.warpAffine(img, T, (side, side), flags=cv.INTER_LINEAR).astype(np.float32)
    alpha = cv.warpAffine(mask, T, (side, side), flags=cv.INTER_NEAREST)
    if fast:
        alpha = cv.GaussianBlur(alpha.astype(np.float32),(3,3),.66)
        pic = pic-cv.GaussianBlur(pic, (0,0), 4.5)*.70
        pic = (pic - (pic*alpha).sum()/max(1.,alpha.sum()))*alpha
    return pic, alpha


class Atlas:
    def __init__(self, path=HERE / 'map.webp'):
        self.base = cv.imdecode(np.fromfile(str(path),dtype=np.uint8), cv.IMREAD_GRAYSCALE)
        if self.base is None or self.base.shape != (4096,6144):
            raise ValueError('map size')
        self.fine = cv.resize(self.base, (3072,2048), interpolation=cv.INTER_AREA)
        raw = cv.resize(self.base, (1536,1024), interpolation=cv.INTER_AREA).astype(np.float32)
        self.small = raw - cv.GaussianBlur(raw,(0,0),4.5)*.7
        self.prev = None

    def guesses(self, img, mask, axis):
        img = cv.GaussianBlur(img,(5,5),1.32)
        rank = []
        for j in range(4):
            angle = axis+j*90
            pic, _ = make_template(img,mask,angle,SCALE/4,34,True)
            res = cv.matchTemplate(self.small, pic, cv.TM_CCOEFF_NORMED)
            for _ in range(2):
                _,score,_,(x,y) = cv.minMaxLoc(res)
                if score < .204:
                    break
                rank.append((score,4*(x+34),4*(y+34),angle))
                res[max(y-30,0):y+30, max(x-30,0):x+30] = -1
        return sorted(rank,reverse=True)

    def refine(self, image, mask, x, y, a, radius, trial):
        size, r = 67, radius
        x0, y0 = max(0,round(x/2)-size-r),max(0,round(y/2)-size-r)
        src = self.fine[y0:round(y/2)+size+r+1, x0:round(x/2)+size+r+1]
        if min(src.shape) < 2*size:
            return (0,0,0,0)
        best = (0,0,0,0)
        for delta in trial:
            angle=(a+delta)%360
            tpl, weight = make_template(image,mask,angle,SCALE/2,size,False)
            result = cv.matchTemplate(src, tpl.astype(np.uint8), cv.TM_CCOEFF_NORMED, mask=weight)
            result[~np.isfinite(result)] = 0
            _,score,_,(u,v)=cv.minMaxLoc(result)
            if best[0]<score<=1.0001:
                best = score, (x0+u+size)*2, (y0+v+size)*2, angle
        return best

    def locate(self, pic, stamp=None):
        stamp = time.monotonic() if stamp is None else stamp
        roi=resize_roi(pic) if pic.shape[:2]!=DIMS else pic
        img=gray(roi)
        axis=compass(img)
        if axis is None:
            self.prev=None
            return None
        mask=weights(roi)
        if mask is None or cv.meanStdDev(img,mask=mask)[1].item() < 12:
            self.prev=None
            return None
        img=cv.GaussianBlur(img,(3,3),.70)
        if self.prev and stamp-self.prev[0]<1.45:
            last,x,y,az=self.prev
            angle=axis+90*round((az-axis)/90)
            result=self.refine(img,mask,x,y,angle,32,[0,-2,2])
            if result[0]>.61:
                return self.commit(stamp,result)
        self.prev=None
        ranked=self.guesses(img,mask,axis)
        if not ranked:
            return None
        best=(0,0,0,0)
        second=0
        for coarse,x,y,a in ranked[:4]:
            if best[0]>.68 and coarse<ranked[0][0]-.078:
                break
            res=self.refine(img,mask,x,y,a,9,[0,-2,2])
            if res[0]>best[0]:
                second=best[0]
                best=res
            else:
                second=max(res[0],second)
        if best[0]<.565 or best[0]-second<.07:
            return None
        return self.commit(stamp,best)

    def commit(self,stamp,result):
        score,x,y,a=result
        self.prev=(stamp,x,y,a)
        return {'x':x,'y':y,'angle':round(a,1),'quality':round(min(1.,score),3)}

def watch(folder):
    import ctypes
    import threading
    from automation.core import capture, window

    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        ctypes.windll.user32.SetProcessDPIAware()
    done = threading.Event()
    def parent_closed():
        try:
            sys.stdin.buffer.read()
        finally:
            done.set()
    threading.Thread(target=parent_closed, daemon=True).start()
    watcher = Atlas(folder / 'map.webp')
    last = None
    output = None
    last_emit = 0.
    unavailable = 0
    def send(data):
        print(json.dumps(data,separators=(',',':')),flush=True)
    while not done.is_set():
        started=time.monotonic()
        hwnd=window.find_game_window()
        state='inactive'
        wait=.48
        msg=None
        if hwnd and window.is_foreground(hwnd) and not window.is_minimized(hwnd):
            left,top,w,h=window.client_rect(hwnd)
            state='size'
            if w>=1000 and h>=560 and abs(w/h-16/9)<.024:
                rx,ry,rw,rh=region(w,h)
                image=capture.capture_screen_bgr(left+rx,top+ry,rw,rh)
                state='search'
                if image is not None and window.is_foreground(hwnd):
                    roi=resize_roi(image)
                    # A static game screen needs only a heartbeat. No frames are saved.
                    if last is not None and np.array_equal(roi,last):
                        pos=output
                    else:
                        pos=watcher.locate(roi)
                        last,output=roi,pos
                    if pos is not None:
                        state='found'
                        msg={'phase':state, **pos}
                    wait=.14 if pos else .42
                else:
                    state='capture'
        if state!='found':
            watcher.prev=None
            if state!='search':
                last=output=None
            unavailable+=1
        else:
            unavailable=0
        if msg or unavailable<=2 or started-last_emit>1.2:
            send(msg or {'phase':state})
            last_emit=started
        done.wait(max(.01,wait-(time.monotonic()-started)))


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog='helper atlas', description="Use a local CN exploration atlas.")
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument('--observe', type=Path, metavar='FOLDER', help='locate the player on an imported atlas')
    actions.add_argument('--install', type=Path, metavar='FOLDER', help='import atlas data into this folder')
    parser.add_argument('zip', type=Path, nargs='?', metavar='ZIP', help='local atlas archive for --install')
    args = parser.parse_args(argv)
    if args.observe is not None and args.zip is not None:
        parser.error('ZIP can only be used with --install')
    return args


def main():
    args = parse_args()
    if args.observe is not None:
        try:
            watch(args.observe)
        except (BrokenPipeError, KeyboardInterrupt):
            pass
    else:
        from automation.tasks.cn_import import install
        install(args.install, args.zip)


if __name__ == '__main__':
    main()
