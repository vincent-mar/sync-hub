#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>

static NSURL *workerURL(void) {
    return [NSBundle.mainBundle.resourceURL URLByAppendingPathComponent:@"runtime/bin/python3.11"];
}

static NSArray<NSString *> *workerArguments(NSString *mode) {
    NSURL *rclone = [[NSBundle.mainBundle.bundleURL URLByAppendingPathComponent:@"Contents/MacOS"]
                    URLByAppendingPathComponent:@"rclone"];
    return @[@"-I", @"-B", @"-m", @"synchub.web", @"--rclone", rclone.path, mode];
}

@interface Desktop : NSObject <NSApplicationDelegate, WKNavigationDelegate>
@property (strong) NSWindow *window;
@property (strong) WKWebView *webView;
@property (strong) NSTextField *status;
@property (strong) NSTask *worker;
@property (strong) NSPipe *startup;
@property (strong) NSMutableData *startupBytes;
@property (strong) NSNumber *port;
@property BOOL quitting;
@end

@implementation Desktop
- (void)installMenu {
    NSMenu *main = [[NSMenu alloc] init];
    NSMenuItem *application = [[NSMenuItem alloc] init];
    NSMenu *applicationMenu = [[NSMenu alloc] initWithTitle:@"Sync Hub"];
    [applicationMenu addItemWithTitle:NSLocalizedString(@"quit", nil)
                              action:@selector(terminate:) keyEquivalent:@"q"];
    application.submenu = applicationMenu;
    [main addItem:application];

    NSMenuItem *editItem = [[NSMenuItem alloc] init];
    NSMenu *edit = [[NSMenu alloc] initWithTitle:NSLocalizedString(@"edit", nil)];
    [edit addItemWithTitle:NSLocalizedString(@"undo", nil) action:@selector(undo:) keyEquivalent:@"z"];
    [edit addItem:NSMenuItem.separatorItem];
    [edit addItemWithTitle:NSLocalizedString(@"cut", nil) action:@selector(cut:) keyEquivalent:@"x"];
    [edit addItemWithTitle:NSLocalizedString(@"copy", nil) action:@selector(copy:) keyEquivalent:@"c"];
    [edit addItemWithTitle:NSLocalizedString(@"paste", nil) action:@selector(paste:) keyEquivalent:@"v"];
    [edit addItemWithTitle:NSLocalizedString(@"select_all", nil)
                    action:@selector(selectAll:) keyEquivalent:@"a"];
    editItem.submenu = edit;
    [main addItem:editItem];
    NSApp.mainMenu = main;
}

- (void)showStatus:(NSString *)key {
    self.status.stringValue = NSLocalizedString(key, nil);
    self.window.contentView = self.status;
}

- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    [self installMenu];
    self.window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 1120, 760)
        styleMask:(NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable |
                   NSWindowStyleMaskMiniaturizable)
        backing:NSBackingStoreBuffered defer:NO];
    self.window.title = @"Sync Hub";
    self.window.minSize = NSMakeSize(680, 520);
    self.window.releasedWhenClosed = NO;
    self.status = [NSTextField wrappingLabelWithString:@""];
    self.status.alignment = NSTextAlignmentCenter;
    [self showStatus:@"starting"];
    [self.window center];
    [self.window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];

    WKWebViewConfiguration *configuration = [[WKWebViewConfiguration alloc] init];
    configuration.websiteDataStore = WKWebsiteDataStore.nonPersistentDataStore;
    configuration.preferences.javaScriptCanOpenWindowsAutomatically = NO;
    self.webView = [[WKWebView alloc] initWithFrame:self.window.contentView.bounds configuration:configuration];
    self.webView.navigationDelegate = self;

    self.startup = [NSPipe pipe];
    self.startupBytes = [NSMutableData data];
    self.worker = [[NSTask alloc] init];
    self.worker.executableURL = workerURL();
    self.worker.arguments = workerArguments(@"--no-browser");
    self.worker.currentDirectoryURL = NSBundle.mainBundle.resourceURL;
    self.worker.standardOutput = self.startup;
    __weak Desktop *desktop = self;
    self.startup.fileHandleForReading.readabilityHandler = ^(NSFileHandle *handle) {
        NSData *data = handle.availableData;
        if (!data.length) handle.readabilityHandler = nil;
        dispatch_async(dispatch_get_main_queue(), ^{
            [desktop acceptStartupData:data];
        });
    };
    self.worker.terminationHandler = ^(NSTask *process) {
        dispatch_async(dispatch_get_main_queue(), ^{
            Desktop *instance = desktop;
            if (!instance) return;
            instance.startup.fileHandleForReading.readabilityHandler = nil;
            if (instance.quitting) {
                [NSApp replyToApplicationShouldTerminate:YES];
            } else {
                [instance showStatus:@"stopped"];
            }
        });
    };
    NSError *error = nil;
    if (![self.worker launchAndReturnError:&error]) {
        self.startup.fileHandleForReading.readabilityHandler = nil;
        NSLog(@"Sync Hub backend launch failed: %@", error.localizedDescription);
        [self showStatus:@"stopped"];
    }
}

- (void)acceptStartupData:(NSData *)data {
    if (self.port || self.quitting || !data.length || !self.worker.running) return;
    if (self.startupBytes.length + data.length > 4096) {
        [self showStatus:@"stopped"];
        [self.worker terminate];
        return;
    }
    [self.startupBytes appendData:data];
    NSString *text = [[NSString alloc] initWithData:self.startupBytes encoding:NSUTF8StringEncoding];
    NSRange newline = [text rangeOfString:@"\n"];
    if (!text || newline.location == NSNotFound) return;
    NSString *line = [text substringToIndex:newline.location];
    NSURL *address = [NSURL URLWithString:line];
    NSString *fragment = address.fragment;
    if (![address.scheme isEqualToString:@"http"] || ![address.host isEqualToString:@"127.0.0.1"] ||
        !address.port || address.port.integerValue < 1 || address.port.integerValue > 65535 ||
        address.user || address.password || address.query || ![address.path isEqualToString:@"/"] ||
        ![fragment hasPrefix:@"ticket="] || fragment.length < 39) {
        [self showStatus:@"stopped"];
        [self.worker terminate];
        return;
    }
    self.port = address.port;
    [self.startupBytes setLength:0];
    self.window.contentView = self.webView;
    [self.webView loadRequest:[NSURLRequest requestWithURL:address]];
}

- (void)webView:(WKWebView *)webView decidePolicyForNavigationAction:(WKNavigationAction *)action
decisionHandler:(void (^)(WKNavigationActionPolicy))decision {
    NSURL *address = action.request.URL;
    BOOL local = [address.scheme isEqualToString:@"http"] && [address.host isEqualToString:@"127.0.0.1"] &&
                 [address.port isEqual:self.port] && !address.user && !address.password && action.targetFrame.isMainFrame;
    decision(local ? WKNavigationActionPolicyAllow : WKNavigationActionPolicyCancel);
}

- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)application {
    return YES;
}

- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)application {
    if (!self.worker.running) return NSTerminateNow;
    self.quitting = YES;
    [self.worker terminate];
    return NSTerminateLater;
}
@end

static int runTool(NSArray<NSString *> *arguments) {
    NSError *error = nil;
    NSTask *tool = [NSTask launchedTaskWithExecutableURL:workerURL()
        arguments:arguments error:&error terminationHandler:nil];
    if (!tool) {
        NSLog(@"Sync Hub tool could not start: %@", error.localizedDescription);
        return 1;
    }
    [tool waitUntilExit];
    return tool.terminationStatus;
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSArray<NSString *> *arguments = NSProcessInfo.processInfo.arguments;
        NSString *option = argc > 1 ? arguments[1] : @"";
        if ([option isEqualToString:@"--self-test"] && argc == 2) {
            return runTool(workerArguments(@"--self-test"));
        }
        NSDictionary *commands = @{@"--profile-preview": @"profile-preview", @"--profile-apply": @"profile-apply",
                                    @"--profile-export": @"profile-export", @"--profile-schema": @"profile-schema"};
        if (commands[option]) {
            NSMutableArray *cli = [NSMutableArray arrayWithArray:@[@"-I", @"-B", @"-m", @"synchub", commands[option]]];
            [cli addObjectsFromArray:[arguments subarrayWithRange:NSMakeRange(2, arguments.count - 2)]];
            return runTool(cli);
        }
        NSApplication *app = NSApplication.sharedApplication;
        __attribute__((objc_precise_lifetime)) Desktop *desktop = [[Desktop alloc] init];
        app.delegate = desktop;
        [app setActivationPolicy:NSApplicationActivationPolicyRegular];
        [app run];
    }
    return 0;
}
