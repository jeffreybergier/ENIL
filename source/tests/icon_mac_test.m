/* Offline icon-scale harness — no account data, no network, no deployment.
 * Run on an explicitly authorized test Mac (verified on Tiger 10.4.11 PPC):
 * prints one PASS/FAIL line per check and exits nonzero on any failure.
 * The scale-2.0 paths are pure rasterization math — they run headless
 * without a HiDPI screen. Mirrors Retro-DLP's mac_toolbar_test icon
 * contract (RDIconTestOnly), adapted to ENIL's ENILIcons/XP_backingScaleFactor
 * /ENILWindowAwareView. */
#import <AppKit/AppKit.h>
#import <math.h>
#import "../macOS/XPAppKit.h"
#import "../macOS/ENILIcons.h"
#import "../macOS/ENILWindowAwareView.h"

static int iconChecks = 0;
static int iconFailures = 0;

static void requireCondition(BOOL condition, NSString *message);

/* Exercise the modern CGFloat-returning selector even on the Tiger runner
 * (Retro-DLP's RDLPBackingScaleProbe pattern). XP_backingScaleFactor is an
 * NSWindow category method, so the probe must BE an NSWindow (category
 * dispatch follows the receiver's class); Tiger's NSWindow has no
 * -backingScaleFactor, so the probe supplies it. */
@interface ENILBackingScaleProbe : NSWindow
- (CGFloat)backingScaleFactor;
@end
@implementation ENILBackingScaleProbe
- (CGFloat)backingScaleFactor { return 2.0; }
@end

/* Count target for the ENILWindowAwareView action. */
@interface ENILIconTestCounter : NSObject {
 @private
  int count_;
}
- (void)count:(id)sender;
- (int)count;
@end
@implementation ENILIconTestCounter
- (void)count:(id)sender { (void)sender; count_++; }
- (int)count { return count_; }
@end

static void requireCondition(BOOL condition, NSString *message)
{
  iconChecks++;
  if (condition) {
    printf("PASS: %s\n", [message UTF8String]);
  } else {
    iconFailures++;
    printf("FAIL: %s\n", [message UTF8String]);
  }
}

/* Check 1 — XP_backingScaleFactor bridge. */
static void testBackingScaleBridge(void)
{
  NSRect probeFrame = NSMakeRect(0.0, 0.0, 10.0, 10.0);
  ENILBackingScaleProbe *probe =
    [[[ENILBackingScaleProbe alloc] initWithContentRect:probeFrame
                                              styleMask:XPWindowStyleMaskTitled
                                                backing:NSBackingStoreBuffered
                                                  defer:YES] autorelease];
  /* A plain NSWindow on Tiger (pre-10.7) genuinely lacks -backingScaleFactor. */
  NSWindow *plain = [[[NSWindow alloc] initWithContentRect:probeFrame
                                                 styleMask:XPWindowStyleMaskTitled
                                                   backing:NSBackingStoreBuffered
                                                     defer:YES] autorelease];
  NSWindow *nilWindow = nil;

  requireCondition([probe XP_backingScaleFactor] == 2.0,
    @"XP_backingScaleFactor preserves the CGFloat through the NSInvocation bridge");
  requireCondition([plain XP_backingScaleFactor] == 1.0,
    @"XP_backingScaleFactor returns 1.0 when the selector is absent (Tiger NSWindow)");
  /* A nil window never enters the category method — nil-messaging yields
   * 0.0 — so the nil-safe 1x contract is completed by ENILIcons' clamp
   * (checked in testScaleClamp). Assert the combined path explicitly. */
  CGFloat nilWindowScale = [nilWindow XP_backingScaleFactor];
  printf("NOTE: nil-messaged XP_backingScaleFactor = %.17g (finite=%d)\n",
         nilWindowScale, isfinite(nilWindowScale));
  NSImage *clamped = [ENILIcons controlIcon:AIFAGear
                                      style:AIFontAwesomeStyleSolid
                                   iconSize:24.0
                                 canvasSize:32.0
                                      scale:nilWindowScale];
  /* The nil-messaging value itself is ABI behaviour (0.0 on 64-bit ABIs,
   * finite garbage on the Tiger PPC ABI), so assert only what ENILIcons
   * owns: whatever a nil window yields, the icon must exist. */
  requireCondition(clamped != nil,
    @"nil-window scale still yields a non-nil icon (the fixed "
    @"missing-icon edge)");
}

/* Check 2 — ENILIcons controlIcon contract at 1x and 2x. */
static void testControlIcons(void)
{
  struct IconCase {
    AIFontAwesomeIcon  icon;
    AIFontAwesomeStyle style;
    CGFloat iconSize;
    CGFloat canvasSize;
    BOOL   pixelContract; /* scan for the uniform-black/transparent contract */
  } cases[] = {
    { AIFACertificate,  AIFontAwesomeStyleSolid,   14.0, 20.0, NO  },
    { AIFAFaceGrin,     AIFontAwesomeStyleRegular, 14.0, 20.0, NO  },
    { AIFATruckRampBox, AIFontAwesomeStyleSolid,   24.0, 32.0, YES },
    { AIFALink,         AIFontAwesomeStyleSolid,   13.0, 16.0, NO  },
    { AIFACircleXmark,  AIFontAwesomeStyleRegular, 14.0, 20.0, NO  },
  };
  unsigned int c, scale;

  for (c = 0; c < sizeof(cases) / sizeof(cases[0]); c++) {
    for (scale = 1; scale <= 2; scale++) {
      CGFloat s = (CGFloat)scale;
      NSImage *icon = [ENILIcons controlIcon:cases[c].icon
                                       style:cases[c].style
                                    iconSize:cases[c].iconSize
                                  canvasSize:cases[c].canvasSize
                                       scale:s];
      NSString *tag = [NSString stringWithFormat:@"(icon=%#x scale=%u)",
                       (unsigned int)cases[c].icon, scale];
      requireCondition(icon != nil,
        [@"ENILIcons renders a non-nil control icon " stringByAppendingString:tag]);
      if (!icon) continue;

      requireCondition(icon == [ENILIcons controlIcon:cases[c].icon
                                                 style:cases[c].style
                                              iconSize:cases[c].iconSize
                                            canvasSize:cases[c].canvasSize
                                                 scale:s],
        [@"ENILIcons reuses the cached image for identical arguments "
         stringByAppendingString:tag]);

      NSArray *reps = [icon representations];
      requireCondition([reps count] == 1 &&
                       [[reps objectAtIndex:0] isKindOfClass:[NSBitmapImageRep class]],
        [@"ENILIcons image carries exactly one NSBitmapImageRep "
         stringByAppendingString:tag]);
      NSBitmapImageRep *bitmap = [reps count] ? [reps objectAtIndex:0] : nil;
      if (![bitmap isKindOfClass:[NSBitmapImageRep class]]) continue;
      NSInteger expectedPixels = (NSInteger)ceil(cases[c].canvasSize * s);
      requireCondition([bitmap pixelsWide] == expectedPixels &&
                       [bitmap pixelsHigh] == expectedPixels,
        [@"ENILIcons backing bitmap is ceil(canvas*scale) pixels square "
         stringByAppendingString:tag]);
      NSSize logicalSize = [icon size];
      requireCondition(logicalSize.width == cases[c].canvasSize &&
                       logicalSize.height == cases[c].canvasSize,
        [@"ENILIcons logical size stays canvasSize points "
         stringByAppendingString:tag]);

      /* setTemplate:/isTemplate: are 10.5+; the Tiger runtime may lack
       * them (AIFontAwesome guards the same way). Skip, don't fail. */
      if ([icon respondsToSelector:@selector(isTemplate)]) {
        requireCondition([icon isTemplate],
          [@"ENILIcons image is a template image (AppKit tints it) "
           stringByAppendingString:tag]);
      } else {
        printf("NOTE: runtime lacks isTemplate — template check skipped %s\n",
               [tag UTF8String]);
      }

      if (cases[c].pixelContract) {
        NSInteger x, y;
        BOOL opaque = NO, transparent = NO, blackOK = YES;
        for (y = 0; y < [bitmap pixelsHigh]; y++) {
          for (x = 0; x < [bitmap pixelsWide]; x++) {
            NSColor *color = [[bitmap colorAtX:x y:y]
              colorUsingColorSpaceName:NSDeviceRGBColorSpace];
            CGFloat r, g, b, a;
            [color getRed:&r green:&g blue:&b alpha:&a];
            if (a < 0.01) transparent = YES;
            if (a > 0.95) {
              opaque = YES;
              if (fabs(r) > 0.02 || fabs(g) > 0.02 || fabs(b) > 0.02)
                blackOK = NO;
            }
          }
        }
        requireCondition(opaque && transparent && blackOK,
          [@"ENILIcons keeps both its glyph and transparent canvas, and "
           @"every painted pixel is uniform black " stringByAppendingString:tag]);
      }
    }
  }
}

/* Check 3 — scale clamping (DEVIATION 1: clamp, never reject). */
static void testScaleClamp(void)
{
  NSImage *zero = [ENILIcons controlIcon:AIFAGear
                                   style:AIFontAwesomeStyleSolid
                                iconSize:24.0
                              canvasSize:32.0
                                   scale:0.0];
  NSImage *one  = [ENILIcons controlIcon:AIFAGear
                                   style:AIFontAwesomeStyleSolid
                                iconSize:24.0
                              canvasSize:32.0
                                   scale:1.0];
  requireCondition(zero != nil,
    @"scale 0.0 (nil-window edge) yields a non-nil icon");
  if (zero && [[zero representations] count]) {
    NSBitmapImageRep *bitmap = [[zero representations] objectAtIndex:0];
    requireCondition([bitmap pixelsWide] == 32 && [bitmap pixelsHigh] == 32,
      @"clamped icon rasterises at 1x (32 px for a 32pt canvas)");
  }
  requireCondition(zero == one,
    @"clamped scale normalises the cache key (0.0 and 1.0 share one image)");

  requireCondition([ENILIcons controlIcon:AIFAGear style:AIFontAwesomeStyleSolid
                                 iconSize:0.0 canvasSize:32.0 scale:1.0] == nil,
    @"iconSize <= 0 is rejected");
  NSImage *nan = [ENILIcons controlIcon:AIFAGear style:AIFontAwesomeStyleSolid
                                iconSize:24.0 canvasSize:32.0
                                     scale:(0.0 / 0.0)];
  requireCondition(nan != nil,
    @"non-finite scale is sanitised to a visible 1x icon, not rejected");
  if (nan && [[nan representations] count]) {
    NSBitmapImageRep *bitmap = [[nan representations] objectAtIndex:0];
    requireCondition([bitmap pixelsWide] == 32 && [bitmap pixelsHigh] == 32,
      @"sanitised non-finite scale rasterises at 1x (32 px)");
  }
  /* The Tiger PPC nil-messaging garbage value (measured 10.4.11: ~1.79e166)
   * must sanitise to a visible icon at the logical canvas size, never to a
   * missing one and never to an astronomical bitmap. The capped pixel count
   * is ceil(canvas * cap) — the same formula the 1x/2x checks above pin
   * exactly; here we assert the parts observed on 10.4.11. */
  NSImage *garbage = [ENILIcons controlIcon:AIFAGear style:AIFontAwesomeStyleSolid
                                    iconSize:24.0 canvasSize:32.0
                                         scale:1.0e166];
  requireCondition(garbage != nil,
    @"absurd scale (PPC nil-messaging garbage) is sanitised, not rejected");
  if (garbage) {
    NSSize logical = [garbage size];
    requireCondition(logical.width == 32.0 && logical.height == 32.0,
      @"sanitised absurd scale keeps the logical canvas size (32pt)");
  }
}

/* Check 4 — ENILWindowAwareView notification behavior. */
static void postScale(NSString *name, id object)
{
  [[NSNotificationCenter defaultCenter] postNotificationName:name
                                                       object:object];
}

static void testWindowAwareView(void)
{
  NSRect frame = NSMakeRect(0.0, 0.0, 120.0, 120.0);
  NSWindow *win1 = [[[NSWindow alloc] initWithContentRect:frame
                                                styleMask:XPWindowStyleMaskTitled
                                                  backing:NSBackingStoreBuffered
                                                    defer:YES] autorelease];
  NSWindow *win2 = [[[NSWindow alloc] initWithContentRect:frame
                                                styleMask:XPWindowStyleMaskTitled
                                                  backing:NSBackingStoreBuffered
                                                    defer:YES] autorelease];
  NSView *content1 = [[[NSView alloc] initWithFrame:frame] autorelease];
  NSView *content2 = [[[NSView alloc] initWithFrame:frame] autorelease];
  [win1 setContentView:content1];
  [win2 setContentView:content2];

  ENILIconTestCounter *counter =
    [[[ENILIconTestCounter alloc] init] autorelease];
  ENILWindowAwareView *view = [[[ENILWindowAwareView alloc]
    initWithFrame:NSMakeRect(0.0, 0.0, 40.0, 40.0)] autorelease];
  [view setWindowChangeTarget:counter action:@selector(count:)];

  [content1 addSubview:view]; /* attach */
  requireCondition([counter count] == 1,
    @"ENILWindowAwareView fires the action once on window attach");

  /* String-literal names: the 10.4 SDK lacks the 10.7+ constant. */
  postScale(@"NSWindowDidChangeBackingPropertiesNotification", win1);
  requireCondition([counter count] == 2,
    @"backing-properties change on the attached window re-fires the action");

  postScale(@"NSWindowDidChangeBackingPropertiesNotification", win2);
  requireCondition([counter count] == 2,
    @"backing-properties change on a different window is ignored (object-scoped)");

  postScale(@"NSWindowDidChangeScreenNotification", win1);
  requireCondition([counter count] == 3,
    @"screen change on the attached window re-fires the action");

  [view removeFromSuperview]; /* detach — observers must go with it */
  postScale(@"NSWindowDidChangeBackingPropertiesNotification", win1);
  postScale(@"NSWindowDidChangeScreenNotification", win1);
  requireCondition([counter count] == 3,
    @"detached view no longer reacts to the old window's scale notifications");

  /* Re-attach still works after the detach cycle. */
  [content2 addSubview:view];
  requireCondition([counter count] == 4,
    @"re-attach to a new window re-fires the action");
  postScale(@"NSWindowDidChangeBackingPropertiesNotification", win2);
  requireCondition([counter count] == 5,
    @"scale notifications are scoped to the newly attached window");
}

/* Run one section; surface an ObjC exception as a FAIL line instead of an
 * uncaught-exception crash so the harness localises its own failures.
 * Plain function pointer — no blocks (the Tiger PPC toolchain lacks them). */
typedef void (*IconTestFn)(void);

static void runSection(NSString *name, IconTestFn section)
{
  @try {
    section();
  } @catch (NSException *exception) {
    iconChecks++;
    iconFailures++;
    printf("FAIL: %s raised <%s> %s\n", [name UTF8String],
           [[exception name] UTF8String], [[exception reason] UTF8String]);
    fflush(stdout);
  }
}

int main(void)
{
  NSAutoreleasePool *pool = [[NSAutoreleasePool alloc] init];
  /* Unbuffered stdout: a crash must not swallow the progress lines. */
  setvbuf(stdout, NULL, _IONBF, 0);
  /* AppKit/WindowServer needed for window creation and the offscreen
   * rasterisation inside AIFontAwesome. */
  [NSApplication sharedApplication];

  runSection(@"backingScaleBridge", testBackingScaleBridge);
  runSection(@"controlIcons", testControlIcons);
  runSection(@"scaleClamp", testScaleClamp);
  runSection(@"windowAwareView", testWindowAwareView);

  [pool drain];
  printf("%s: %d checks, %d failures\n",
         iconFailures ? "FAIL" : "PASS", iconChecks, iconFailures);
  return iconFailures ? 1 : 0;
}
