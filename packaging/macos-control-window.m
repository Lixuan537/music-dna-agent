#import <Cocoa/Cocoa.h>

@interface MusicDNAAppDelegate : NSObject <NSApplicationDelegate, NSWindowDelegate>
@property(nonatomic, strong) NSWindow *window;
@property(nonatomic, strong) NSTextField *statusLabel;
@property(nonatomic, strong) NSButton *openButton;
@property(nonatomic, strong) NSTask *serverProcess;
@property(nonatomic, strong) NSURL *serviceURL;
@property(nonatomic, strong) NSURL *portFileURL;
@property(nonatomic, strong) NSTimer *pollTimer;
@property(nonatomic, assign) BOOL openedInitialPage;
@end

@implementation MusicDNAAppDelegate

- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    [self buildWindow];
    [self startServer];
}

- (void)buildWindow {
    self.window = [[NSWindow alloc]
        initWithContentRect:NSMakeRect(0, 0, 520, 300)
                  styleMask:(NSWindowStyleMaskTitled |
                             NSWindowStyleMaskClosable |
                             NSWindowStyleMaskMiniaturizable)
                    backing:NSBackingStoreBuffered
                      defer:NO];
    self.window.title = @"Music DNA Agent";
    self.window.releasedWhenClosed = NO;
    self.window.delegate = self;
    [self.window center];

    NSView *content = self.window.contentView;

    NSTextField *title = [NSTextField labelWithString:@"Music DNA Agent"];
    title.frame = NSMakeRect(40, 220, 440, 36);
    title.font = [NSFont systemFontOfSize:26 weight:NSFontWeightSemibold];
    title.alignment = NSTextAlignmentCenter;
    [content addSubview:title];

    NSTextField *help = [NSTextField wrappingLabelWithString:
        @"本地音乐分析服务正在运行。\nLocal music analysis service is running."];
    help.frame = NSMakeRect(55, 160, 410, 48);
    help.font = [NSFont systemFontOfSize:15];
    help.alignment = NSTextAlignmentCenter;
    [content addSubview:help];

    self.statusLabel = [NSTextField labelWithString:@"正在启动… / Starting…"];
    self.statusLabel.frame = NSMakeRect(40, 118, 440, 24);
    self.statusLabel.font = [NSFont systemFontOfSize:13];
    self.statusLabel.textColor = NSColor.secondaryLabelColor;
    self.statusLabel.alignment = NSTextAlignmentCenter;
    [content addSubview:self.statusLabel];

    self.openButton = [NSButton buttonWithTitle:@"打开页面 / Open Page"
                                         target:self
                                         action:@selector(openPage:)];
    self.openButton.frame = NSMakeRect(80, 55, 220, 42);
    self.openButton.bezelStyle = NSBezelStyleRounded;
    self.openButton.enabled = NO;
    [content addSubview:self.openButton];

    NSButton *quitButton = [NSButton buttonWithTitle:@"退出 / Quit"
                                              target:self
                                              action:@selector(quitApplication:)];
    quitButton.frame = NSMakeRect(320, 55, 120, 42);
    quitButton.bezelStyle = NSBezelStyleRounded;
    [content addSubview:quitButton];

    [self.window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];
}

- (void)startServer {
    NSURL *executable = NSBundle.mainBundle.executableURL;
    if (executable == nil) {
        [self showFailure:@"找不到启动程序 / Launcher not found"];
        return;
    }

    NSURL *serverExecutable = [[executable URLByDeletingLastPathComponent]
        URLByAppendingPathComponent:@"Music DNA Agent Server"];
    if (![NSFileManager.defaultManager isExecutableFileAtPath:serverExecutable.path]) {
        [self showFailure:@"找不到后台服务 / Server executable not found"];
        return;
    }

    NSString *portFilename = [NSString stringWithFormat:@"music-dna-agent-%d.url",
        NSProcessInfo.processInfo.processIdentifier];
    self.portFileURL = [[NSURL fileURLWithPath:NSTemporaryDirectory() isDirectory:YES]
        URLByAppendingPathComponent:portFilename];
    [NSFileManager.defaultManager removeItemAtURL:self.portFileURL error:nil];

    NSMutableDictionary<NSString *, NSString *> *environment =
        [NSProcessInfo.processInfo.environment mutableCopy];
    environment[@"MUSIC_DNA_AGENT_SKIP_BROWSER"] = @"1";
    environment[@"MUSIC_DNA_AGENT_PORT_FILE"] = self.portFileURL.path;

    NSTask *process = [[NSTask alloc] init];
    process.executableURL = serverExecutable;
    process.environment = environment;
    NSError *error = nil;
    if (![process launchAndReturnError:&error]) {
        [self showFailure:@"无法启动后台服务 / Unable to start service"];
        return;
    }

    self.serverProcess = process;
    self.pollTimer = [NSTimer scheduledTimerWithTimeInterval:0.25
                                                      target:self
                                                    selector:@selector(checkServer:)
                                                    userInfo:nil
                                                     repeats:YES];
}

- (void)checkServer:(NSTimer *)timer {
    if (self.serviceURL == nil) {
        NSString *value = [NSString stringWithContentsOfURL:self.portFileURL
                                                   encoding:NSUTF8StringEncoding
                                                      error:nil];
        value = [value stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
        if (value.length > 0) {
            self.serviceURL = [NSURL URLWithString:value];
        }
    }

    if (self.serviceURL == nil) {
        return;
    }

    NSURL *healthURL = [self.serviceURL URLByAppendingPathComponent:@"_stcore/health"];
    NSData *data = [NSData dataWithContentsOfURL:healthURL options:NSDataReadingUncached error:nil];
    NSString *response = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding];
    if ([response isEqualToString:@"ok"]) {
        [self serverReady];
    }
}

- (void)serverReady {
    [self.pollTimer invalidate];
    self.pollTimer = nil;
    self.statusLabel.stringValue = @"已就绪 / Ready";
    self.statusLabel.textColor = NSColor.systemGreenColor;
    self.openButton.enabled = YES;
    if (!self.openedInitialPage) {
        self.openedInitialPage = YES;
        [self openPage:nil];
    }
}

- (void)showFailure:(NSString *)message {
    [self.pollTimer invalidate];
    self.pollTimer = nil;
    self.statusLabel.stringValue = message;
    self.statusLabel.textColor = NSColor.systemRedColor;
    self.openButton.enabled = NO;
}

- (void)openPage:(id)sender {
    if (self.serviceURL == nil) {
        return;
    }
    [NSWorkspace.sharedWorkspace openURL:self.serviceURL];
    [self.window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];
}

- (void)quitApplication:(id)sender {
    [NSApp terminate:nil];
}

- (BOOL)applicationShouldHandleReopen:(NSApplication *)sender
                    hasVisibleWindows:(BOOL)hasVisibleWindows {
    [self.window makeKeyAndOrderFront:nil];
    [sender activateIgnoringOtherApps:YES];
    [self openPage:nil];
    return YES;
}

- (void)applicationWillTerminate:(NSNotification *)notification {
    [self.pollTimer invalidate];
    if (self.serverProcess.running) {
        [self.serverProcess terminate];
    }
    if (self.portFileURL != nil) {
        [NSFileManager.defaultManager removeItemAtURL:self.portFileURL error:nil];
    }
}

@end

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSApplication *application = NSApplication.sharedApplication;
        MusicDNAAppDelegate *delegate = [[MusicDNAAppDelegate alloc] init];
        application.activationPolicy = NSApplicationActivationPolicyRegular;
        application.delegate = delegate;
        [application run];
    }
    return 0;
}
