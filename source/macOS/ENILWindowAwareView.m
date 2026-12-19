#import "ENILWindowAwareView.h"
#import "XPFoundation.h"

/* String notification names: the 10.4 SDK lacks the
 * NSWindowDidChangeBackingPropertiesNotification constant (10.7+), and one
 * literal pair keeps a single code path for both OS generations (Retro-DLP
 * does the same). Both notifications post on the main thread. */

@implementation ENILWindowAwareView

- (void)setWindowChangeTarget:(id)target action:(SEL)action;
{
  windowTarget_ = target;
  windowAction_ = action;
}

- (void)enil_fireWindowChangeAction;
{
  if (!windowTarget_ || !windowAction_) return;
  if (![windowTarget_ respondsToSelector:windowAction_]) {
    ENILLog(@"ENILWindowAwareView.windowChange", @"target does not "
          @"respond to %@", NSStringFromSelector(windowAction_));
    return;
  }
  [windowTarget_ performSelector:windowAction_ withObject:self];
}

- (void)enil_removeScaleObservers;
{
  if (!observedWindow_) return;
  [[NSNotificationCenter defaultCenter] removeObserver:self
    name:@"NSWindowDidChangeBackingPropertiesNotification"
    object:observedWindow_];
  [[NSNotificationCenter defaultCenter] removeObserver:self
    name:@"NSWindowDidChangeScreenNotification"
    object:observedWindow_];
  observedWindow_ = nil;
}

- (void)enil_windowScaleChanged:(NSNotification *)note;
{
  (void)note;
  [self enil_fireWindowChangeAction];
}

- (void)viewDidMoveToWindow;
{
  [super viewDidMoveToWindow];
  if (![self window]) {
    /* Detached — the scale observers must not outlive the attachment. */
    [self enil_removeScaleObservers];
    return;
  }
  if ([self window] != observedWindow_) {
    [self enil_removeScaleObservers];
    observedWindow_ = [self window]; /* not retained — scoping only */
    [[NSNotificationCenter defaultCenter] addObserver:self
      selector:@selector(enil_windowScaleChanged:)
          name:@"NSWindowDidChangeBackingPropertiesNotification"
        object:[self window]];
    [[NSNotificationCenter defaultCenter] addObserver:self
      selector:@selector(enil_windowScaleChanged:)
          name:@"NSWindowDidChangeScreenNotification"
        object:[self window]];
  }
  [self enil_fireWindowChangeAction];
}

- (void)dealloc;
{
  /* NSNotificationCenter on this OS generation holds observers unsafely —
   * a notification posted after dealloc would crash. Remove explicitly. */
  [self enil_removeScaleObservers];
  [super dealloc];
}

@end
