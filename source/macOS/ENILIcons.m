#import "ENILIcons.h"
#import "AIFontAwesome.h"
#import "XPAppKit.h" /* XPCompositingOperation* — the deprecated-constant policy home */
#import <math.h>

/* Render-scale cap. Current HiDPI displays are 2x; the cap leaves headroom
 * for future ones without letting an absurd scale (Tiger PPC nil-messaging
 * garbage reaches ~1e166) allocate an astronomical bitmap. */
static const CGFloat kENILIconsMaxRenderScale = 4.0;

/* ENIL's Font Awesome icon factory. Ported from Retro-DLP's
 * RDLPAppKit controlIcon:style:iconSize:canvasSize:scale: with two
 * deliberate deviations, marked DEVIATION below.
 *
 * MRC throughout (the macOS target is MRC): no dot syntax, no blocks, no
 * properties — explicit bracket sends and balanced retains/releases. */
@implementation ENILIcons

+ (NSImage *)controlIcon:(AIFontAwesomeIcon)icon
                   style:(AIFontAwesomeStyle)style
                iconSize:(CGFloat)iconSize
              canvasSize:(CGFloat)canvasSize
                   scale:(CGFloat)scale;
{
  /* Geometry validation mirrors Retro-DLP. Scale is SANITISED, not validated
   * (DEVIATION 1): call sites read it from [[window] XP_backingScaleFactor],
   * and a nil window never enters the category method — on the Tiger PPC ABI
   * that nil-messaging leaves the return register holding garbage (measured
   * on 10.4.11: ~1.79e166), so every non-finite, sub-1.0 or absurd scale
   * must still degrade to a visible icon, never to a missing one: non-finite
   * or < 1.0 → 1.0; above kENILIconsMaxRenderScale → the cap. */
  if (!isfinite(iconSize) || !isfinite(canvasSize) ||
      iconSize <= 0.0 || canvasSize < iconSize)
    return nil;

  CGFloat renderScale;
  if (!isfinite(scale) || scale < 1.0) {
    renderScale = 1.0;
  } else {
    renderScale = (scale > kENILIconsMaxRenderScale)
                ? kENILIconsMaxRenderScale : scale;
  }
  if (canvasSize * renderScale > 4096.0) return nil;

  /* Main-thread-only cache: every call site is main-thread UI code (toolbar
   * factories, segmented-control rebuilds, window-change handlers). Static
   * leak-by-design like Retro-DLP's — bounded by the distinct
   * (icon, style, iconSize, canvasSize, scale) combinations a session
   * actually rasterises. */
  static NSMutableDictionary *cache = nil;
  if (!cache) cache = [[NSMutableDictionary alloc] init];

  NSArray *key = [NSArray arrayWithObjects:
    [NSNumber numberWithUnsignedInt:(unsigned int)icon],
    [NSNumber numberWithInt:(int)style],
    [NSNumber numberWithDouble:iconSize],
    [NSNumber numberWithDouble:canvasSize],
    [NSNumber numberWithDouble:renderScale], nil];
  NSImage *image = [cache objectForKey:key];
  if (image) return image;

  /* The lockFocus-built mask from AIFontAwesome, re-drawn below into a
   * bitmap with exact pixel dimensions. */
  NSImage *mask = [AIFontAwesome imageForIcon:icon
                                        style:style
                                     iconSize:iconSize
                                   canvasSize:canvasSize
                                        scale:renderScale];
  if (!mask) return nil;

  NSInteger pixels = (NSInteger)ceil(canvasSize * renderScale);
  NSBitmapImageRep *bitmap = [[[NSBitmapImageRep alloc]
    initWithBitmapDataPlanes:NULL
                   pixelsWide:pixels
                   pixelsHigh:pixels
                bitsPerSample:8
              samplesPerPixel:4
                     hasAlpha:YES
                     isPlanar:NO
               colorSpaceName:NSDeviceRGBColorSpace
                 bytesPerRow:0
                bitsPerPixel:0] autorelease];
  if (!bitmap) return nil;

  NSGraphicsContext *context =
    [NSGraphicsContext graphicsContextWithBitmapImageRep:bitmap];
  if (!context) return nil;

  [NSGraphicsContext saveGraphicsState];
  [NSGraphicsContext setCurrentContext:context];
  NSAffineTransform *transform = [NSAffineTransform transform];
  [transform scaleBy:(CGFloat)pixels / canvasSize];
  [transform concat];
  NSRect canvas = NSMakeRect(0.0, 0.0, canvasSize, canvasSize);
  [mask drawInRect:canvas fromRect:NSZeroRect
         operation:XPCompositingOperationCopy fraction:1.0];
  /* Uniform-black pixel contract: whatever antialiasing the mask carry,
   * every painted pixel ends up pure black on transparent — AppKit tints
   * template images from the alpha channel, not the colour. */
  [[NSColor blackColor] set];
  NSRectFillUsingOperation(canvas, XPCompositingOperationSourceIn);
  [NSGraphicsContext restoreGraphicsState];

  /* Logical size stays canvasSize points; the backing store carries
   * canvasSize * renderScale device pixels — crisp at the display's scale,
   * drawn 1:1 by NSToolbar / NSSegmentedControl. */
  [bitmap setSize:NSMakeSize(canvasSize, canvasSize)];
  image = [[[NSImage alloc] initWithSize:NSMakeSize(canvasSize, canvasSize)]
           autorelease];
  [image addRepresentation:bitmap];

  /* DEVIATION 2 (from Retro-DLP's setTemplate:NO): preserve the template
   * state. ENIL's icons are template images AppKit tints (see the toolbar
   * factory's "Template image — AppKit tints" comment); the user complaint
   * this fixes is scale, not colour, so ENIL's tinting behaviour must not
   * change. setTemplate: is 10.5+ — guard for the Tiger runtime, the same
   * guard AIFontAwesome itself uses. */
  if ([image respondsToSelector:@selector(setTemplate:)])
    [image setTemplate:YES];

  [cache setObject:image forKey:key];
  return image;
}

@end
