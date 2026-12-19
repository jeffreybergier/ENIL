#import <AppKit/AppKit.h>
#import "AIFontAwesome.h"

/* Cached, scale-normalised Font Awesome control icons for ENIL's UI.
 *
 * +controlIcon:style:iconSize:canvasSize:scale: re-rasterises the glyph into
 * an explicit NSBitmapImageRep with deterministic pixel dimensions
 * (ceil(canvasSize * scale)), so the image is crisp at the display's backing
 * scale — the same contract Retro-DLP renders with. Results are cached per
 * (icon, style, iconSize, canvasSize, scale), so repeated call sites share
 * one rasterisation. Ported from Retro-DLP's RDLPAppKit controlIcon with two
 * deliberate deviations (scale clamping, template preservation) documented in
 * ENILIcons.m. */
@interface ENILIcons : NSObject

/* Returns an autoreleased NSImage whose logical size is canvasSize points and
 * whose backing bitmap is ceil(canvasSize * scale) pixels square, or nil on
 * invalid arguments / unrenderable glyph. `scale` is the display backing
 * scale and is sanitised, never rejected: non-finite or sub-1.0 values (a nil
 * window's 0.0, or PPC nil-messaging garbage) clamp to 1.0, and absurd values
 * clamp to a 4.0 cap, so a missing scale degrades to a 1x icon, never to a
 * missing one. Main thread only. */
+ (NSImage *)controlIcon:(AIFontAwesomeIcon)icon
                   style:(AIFontAwesomeStyle)style
                iconSize:(CGFloat)iconSize
              canvasSize:(CGFloat)canvasSize
                   scale:(CGFloat)scale;
@end
