"""Bake the rotating dashboard sculpture with NumPy and Pillow."""
from pathlib import Path

import numpy as np
from numpy import cos, sin
from PIL import Image

SIZE = 192
COUNT = 144


def surface():
    # Uniform spherical samples avoid crowding the poles of each lobe.
    i = np.arange(170000, dtype=np.float32)
    v = 1 - 2*(i+.5)/len(i)
    r = np.sqrt(1-v*v)
    u, w = r*cos(i*2.399963), r*sin(i*2.399963)
    parts = []
    for side in (-1, 1):
        # Flatten the medial wall and round the lateral cortex.
        x = 81*u
        y = 53*v + 5*u + 6*u*u
        z = np.maximum(.6, 23 + 41*w + 3*(1-w*w))
        a = x + 5*sin(y*.16+z*.08) + 3*sin(.23*z+.08*x)
        b = y + 5*sin(x*.13-z*.07) + 2*sin(.29*x+.13*y)
        f = sin(a*.21 + z*.11 + side) + .76*cos(.24*b-.12*z) + .52*sin(.24*z+.12*b+.08*a)
        fissure = np.exp(-((y-9+.22*x+3*sin(.09*x))/3)**2) * (x<24)*(x>-48)*(w>0)
        groove = 7*np.exp(-3*f*f) + 6*fissure
        parts.append((x-u*groove, y-18-v*groove, side*(z-np.maximum(w,0)*groove+1), groove))
        # The cerebellum has much finer, nearly parallel folds.
        folds = 1.5*(1+sin(34*v+3*u+2*w))
        parts.append((34+(31-folds)*u, 31+21*v, side*(17+(19-folds)*w), folds))
    parts.append((13+9*u+8*v, 46+29*v, 10*w, 0*w))
    return np.concatenate(parts, axis=1)


def frame(model, angle):
    x, y, z, groove = model
    c, s = cos(angle), sin(angle)
    d = z*c-x*s
    # Tilt the view slightly to expose the division between hemispheres.
    px = (SIZE + 2*(x*c+z*s)).astype(int)
    py = (SIZE + 2*(y*.98+d*.19)).astype(int)
    depth = d*.98-y*.19
    index = py*SIZE*2 + px
    buf = np.full(4*SIZE*SIZE, -200., dtype=np.float32)
    np.maximum.at(buf, index, depth)
    visible = depth == buf[index]
    shade = np.ones_like(buf)
    shade[index[visible]] = np.exp(-.155*groove[visible])
    depth = buf.reshape(2*SIZE, 2*SIZE)
    for axis in (0, 1):
        depth = np.maximum.reduce([depth, np.roll(depth, 1, axis), np.roll(depth, -1, axis)])
    mask = depth > -150
    # Smooth subpixel sampling noise without softening the silhouette.
    for _ in range(5):
        depth = (4*depth + sum(np.roll(depth, n, ax) for n in (-1, 1) for ax in (0, 1)))/8
    dy, dx = np.gradient(depth*2)
    nz = 1/np.sqrt(1+dx*dx+dy*dy)
    diffuse = np.maximum(0, (.65+.42*dx+.64*dy)*nz)
    shine = np.maximum(0, (.92+.22*dx+.32*dy)*nz)**18
    value = (.22+.82*diffuse)*shade.reshape(mask.shape)*np.clip(.75+depth/220,.38,1)
    rim = (1-nz)**3
    rgb = (value[...,None]*[114, 192, 233] + shine[...,None]*[86, 69, 58]
           + rim[...,None]*[20, 106, 157] + [3, 9, 25])
    rgba = np.dstack((rgb, mask*255)).clip(0,255).astype('uint8')
    return Image.fromarray(rgba).resize((SIZE,SIZE), Image.Resampling.LANCZOS)


if __name__ == '__main__':
    model = surface()
    atlas = Image.new('RGBA', (SIZE*12, SIZE*12))
    for i in range(COUNT):
        tile = frame(model, 2*np.pi*i/COUNT)
        atlas.paste(tile, (i%12*SIZE, i//12*SIZE))
    atlas.save(Path(__file__).resolve().parents[1]/'desktop'/'cortex.png')
