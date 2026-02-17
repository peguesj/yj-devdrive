#!/usr/bin/env python3
"""Generate DevDrive app icons in Apple's iOS 18 style."""
import os
from pathlib import Path

try:
    import Cocoa
    import Quartz
    HAS_PYOBJC = True
except ImportError:
    HAS_PYOBJC = False

SIZES = [16, 32, 64, 128, 256, 512, 1024]
OUTPUT_DIR = Path(os.path.expanduser("~/tools/yj-devdrive/swift_app/Sources/DevDrive/Assets.xcassets/AppIcon.appiconset"))

def generate_icon(size, dark=False, mono=False):
    """Generate a single icon at the given size."""
    colorspace = Quartz.CGColorSpaceCreateDeviceRGB()
    ctx = Quartz.CGBitmapContextCreate(
        None, size, size, 8, size * 4, colorspace,
        Quartz.kCGImageAlphaPremultipliedLast
    )
    
    rect = Quartz.CGRectMake(0, 0, size, size)
    corner_radius = size * 0.2237

    path = Quartz.CGPathCreateMutable()
    Quartz.CGPathAddRoundedRect(path, None, rect, corner_radius, corner_radius)
    Quartz.CGContextAddPath(ctx, path)
    Quartz.CGContextClip(ctx)
    
    if mono:
        Quartz.CGContextSetRGBFillColor(ctx, 0.2, 0.2, 0.2, 1.0)
        Quartz.CGContextFillRect(ctx, rect)
    else:
        if dark:
            colors = [(0.02, 0.01, 0.08, 1.0), (0.05, 0.04, 0.18, 1.0), (0.08, 0.55, 0.62, 1.0)]
        else:
            colors = [(0.06, 0.05, 0.16, 1.0), (0.19, 0.17, 0.39, 1.0), (0.14, 0.78, 0.86, 1.0)]
        
        cf_colors = []
        for r, g, b, a in colors:
            cf_colors.append(Quartz.CGColorCreate(colorspace, (r, g, b, a)))
        
        gradient = Quartz.CGGradientCreateWithColors(
            colorspace,
            cf_colors,
            [0.0, 0.5, 1.0]
        )
        
        Quartz.CGContextDrawLinearGradient(
            ctx, gradient,
            Quartz.CGPointMake(0, size), Quartz.CGPointMake(size, 0),
            0
        )
    
    drive_w = size * 0.5
    drive_h = size * 0.2
    drive_x = (size - drive_w) / 2
    drive_y = size * 0.32
    
    if mono:
        Quartz.CGContextSetRGBFillColor(ctx, 0.9, 0.9, 0.9, 1.0)
    else:
        Quartz.CGContextSetRGBFillColor(ctx, 1.0, 1.0, 1.0, 0.95)
    
    drive_corner = size * 0.03
    drive_rect = Quartz.CGRectMake(drive_x, drive_y, drive_w, drive_h)
    drive_path = Quartz.CGPathCreateMutable()
    Quartz.CGPathAddRoundedRect(drive_path, None, drive_rect, drive_corner, drive_corner)
    Quartz.CGContextAddPath(ctx, drive_path)
    Quartz.CGContextFillPath(ctx)
    
    light_r = size * 0.02
    light_x = drive_x + drive_w - size * 0.08
    light_y = drive_y + drive_h / 2
    if mono:
        Quartz.CGContextSetRGBFillColor(ctx, 0.5, 0.5, 0.5, 1.0)
    else:
        Quartz.CGContextSetRGBFillColor(ctx, 0.2, 0.9, 0.5, 1.0)
    Quartz.CGContextFillEllipseInRect(ctx, Quartz.CGRectMake(light_x - light_r, light_y - light_r, light_r * 2, light_r * 2))
    
    arrow_x = size * 0.5
    arrow_top = size * 0.72
    arrow_bot = size * 0.58
    arrow_w = size * 0.06
    shaft_w = size * 0.025
    
    if mono:
        Quartz.CGContextSetRGBFillColor(ctx, 0.9, 0.9, 0.9, 1.0)
    else:
        Quartz.CGContextSetRGBFillColor(ctx, 1.0, 1.0, 1.0, 0.9)
    
    up_path = Quartz.CGPathCreateMutable()
    Quartz.CGPathMoveToPoint(up_path, None, arrow_x, arrow_top)
    Quartz.CGPathAddLineToPoint(up_path, None, arrow_x - arrow_w, arrow_top - arrow_w)
    Quartz.CGPathAddLineToPoint(up_path, None, arrow_x - shaft_w, arrow_top - arrow_w)
    Quartz.CGPathAddLineToPoint(up_path, None, arrow_x - shaft_w, arrow_bot + arrow_w)
    Quartz.CGPathAddLineToPoint(up_path, None, arrow_x - arrow_w, arrow_bot + arrow_w)
    Quartz.CGPathAddLineToPoint(up_path, None, arrow_x, arrow_bot)
    Quartz.CGPathAddLineToPoint(up_path, None, arrow_x + arrow_w, arrow_bot + arrow_w)
    Quartz.CGPathAddLineToPoint(up_path, None, arrow_x + shaft_w, arrow_bot + arrow_w)
    Quartz.CGPathAddLineToPoint(up_path, None, arrow_x + shaft_w, arrow_top - arrow_w)
    Quartz.CGPathAddLineToPoint(up_path, None, arrow_x + arrow_w, arrow_top - arrow_w)
    Quartz.CGPathCloseSubpath(up_path)
    Quartz.CGContextAddPath(ctx, up_path)
    Quartz.CGContextFillPath(ctx)
    
    image = Quartz.CGBitmapContextCreateImage(ctx)
    return image

def save_png(image, path, size):
    """Save CGImage as PNG."""
    url = Quartz.CFURLCreateWithFileSystemPath(None, str(path), Quartz.kCFURLPOSIXPathStyle, False)
    dest = Quartz.CGImageDestinationCreateWithURL(url, "public.png", 1, None)
    Quartz.CGImageDestinationAddImage(dest, image, None)
    Quartz.CGImageDestinationFinalize(dest)

if HAS_PYOBJC:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    
    contents_images = []
    
    for size in SIZES:
        img = generate_icon(size)
        fname = f"icon_{size}x{size}.png"
        save_png(img, OUTPUT_DIR / fname, size)
        contents_images.append({"filename": fname, "idiom": "mac", "scale": "1x", "size": f"{size}x{size}"})
        print(f"Generated {fname}")
        
        if size <= 512:
            img2x = generate_icon(size * 2)
            fname2x = f"icon_{size}x{size}@2x.png"
            save_png(img2x, OUTPUT_DIR / fname2x, size * 2)
            contents_images.append({"filename": fname2x, "idiom": "mac", "scale": "2x", "size": f"{size}x{size}"})
            print(f"Generated {fname2x}")
    
    for size in [128, 256, 512, 1024]:
        img = generate_icon(size, dark=True)
        fname = f"icon_{size}x{size}_dark.png"
        save_png(img, OUTPUT_DIR / fname, size)
        print(f"Generated {fname} (dark)")
    
    for size in [16, 22, 32, 64]:
        img = generate_icon(size, mono=True)
        fname = f"menubar_{size}x{size}.png"
        save_png(img, OUTPUT_DIR / fname, size)
        print(f"Generated {fname} (mono)")
    
    import json
    contents = {"images": contents_images, "info": {"author": "xcode", "version": 1}}
    (OUTPUT_DIR / "Contents.json").write_text(json.dumps(contents, indent=2))
    print("Updated Contents.json")
    print(f"Total files: {len(list(OUTPUT_DIR.glob('*.png')))}")
else:
    print("PyObjC not available, generating placeholder icons with PIL or skipping")
    try:
        from PIL import Image, ImageDraw
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        
        contents_images = []
        
        for size in SIZES:
            img = Image.new('RGBA', (size, size), (15, 12, 41, 255))
            draw = ImageDraw.Draw(img)
            for y in range(size):
                ratio = y / size
                r = int(15 + (36 - 15) * ratio)
                g = int(12 + (198 - 12) * ratio)
                b = int(41 + (220 - 41) * ratio)
                draw.line([(0, y), (size, y)], fill=(r, g, b, 255))
            
            dw, dh = int(size*0.5), int(size*0.2)
            dx, dy = (size-dw)//2, int(size*0.35)
            draw.rounded_rectangle([dx, dy, dx+dw, dy+dh], radius=int(size*0.03), fill=(255,255,255,240))
            
            lx = dx + dw - int(size*0.08)
            ly = dy + dh//2
            lr = int(size*0.02)
            draw.ellipse([lx-lr, ly-lr, lx+lr, ly+lr], fill=(50,230,128,255))
            
            fname = f"icon_{size}x{size}.png"
            img.save(OUTPUT_DIR / fname)
            contents_images.append({"filename": fname, "idiom": "mac", "scale": "1x", "size": f"{size}x{size}"})
            print(f"Generated {fname}")
            
            if size <= 512:
                img2x = img.resize((size*2, size*2), Image.LANCZOS)
                fname2x = f"icon_{size}x{size}@2x.png"
                img2x.save(OUTPUT_DIR / fname2x)
                contents_images.append({"filename": fname2x, "idiom": "mac", "scale": "2x", "size": f"{size}x{size}"})
                print(f"Generated {fname2x}")
        
        for size in [16, 22, 32, 64]:
            img = Image.new('RGBA', (size, size), (51, 51, 51, 255))
            draw = ImageDraw.Draw(img)
            dw, dh = int(size*0.5), int(size*0.2)
            dx, dy = (size-dw)//2, int(size*0.35)
            draw.rounded_rectangle([dx, dy, dx+dw, dy+dh], radius=max(1,int(size*0.03)), fill=(230,230,230,255))
            fname = f"menubar_{size}x{size}.png"
            img.save(OUTPUT_DIR / fname)
            print(f"Generated {fname} (mono)")
        
        import json
        contents = {"images": contents_images, "info": {"author": "xcode", "version": 1}}
        (OUTPUT_DIR / "Contents.json").write_text(json.dumps(contents, indent=2))
        print("Updated Contents.json")
    except ImportError:
        print("Neither PyObjC nor PIL available. Cannot generate icons.")
