#import <AppKit/AppKit.h>

/* NSView that forwards -viewDidMoveToWindow to a target once a window is
 * present. Lets a controller defer window-scale-dependent work (e.g.
 * AIFontAwesome rasterisation) until the backing scale is known and correct.
 *
 * Actual coverage of the target/action:
 *   - the view attaches to a window (initial attach, or a re-attach after
 *     being moved out and back in), and
 *   - the attached window posts NSWindowDidChangeBackingProperties or
 *     NSWindowDidChangeScreen — i.e. it moves to a display with a different
 *     backing scale, or the screen configuration changes.
 * The scale observers are scoped to the attached window and removed on
 * detach and in -dealloc. (viewDidMoveToWindow alone does NOT fire when a
 * window merely moves between screens — that is what the observers add.) */
@interface ENILWindowAwareView : NSView {
 @private
  id       windowTarget_;   /* not retained — controller owns the view */
  SEL      windowAction_;
  NSWindow *observedWindow_; /* not retained — observer scoping only */
}
- (void)setWindowChangeTarget:(id)target action:(SEL)action;
@end
