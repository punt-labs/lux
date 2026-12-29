/* Contents/MacOS/Lux: runs the Display inside Lux.app, so macOS calls it Lux.
 *
 * launchd starts it with arguments: the tool environment's python, then
 * luxd-display. It loads that Python into this process, because macOS takes an
 * app's name and icon from the bundle around the running executable.
 *
 * A click in the Dock or Finder starts it with no arguments. It then only asks
 * launchd to run the job. The job's label is this app's bundle id. Running it by
 * hand, with or without arguments, does the same.
 *
 * tools/build_macos_app.py compiles it. Rebuild the app after any change here.
 */
#include <CoreFoundation/CoreFoundation.h>
#include <dlfcn.h>
#include <errno.h>
#include <glob.h>
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <spawn.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <syslog.h>
#include <unistd.h>

#ifndef LUX_SOURCE_STAMP
#error "build this with tools/build_macos_app.py"
#endif

/* A test finds this text in the committed program to catch a missed rebuild. */
__attribute__((used)) static const char source_stamp[] = LUX_SOURCE_STAMP;

extern char **environ;

typedef int (*python_main)(int, char **);

/* Waits until the user answers; a message that fades is easily missed. */
static void alert(CFStringRef message) {
  CFOptionFlags answer;
  CFUserNotificationDisplayAlert(0, kCFUserNotificationCautionAlertLevel, NULL, NULL,
                                 NULL, CFSTR("Lux could not start"), message, NULL,
                                 NULL, NULL, &answer);
}

/* Finds the library that belongs to the python link's current target, so a Python
 * upgrade needs no change to the app. */
static bool find_library(const char *python, char *library, size_t size) {
  char target[PATH_MAX], folder[PATH_MAX], base[PATH_MAX], pattern[PATH_MAX];
  glob_t found;
  if (!realpath(python, target) || !dirname_r(target, folder) ||
      !dirname_r(folder, base))
    return false;
  snprintf(library, size, "%s/Python", base); /* a framework, such as Homebrew's */
  snprintf(pattern, sizeof pattern, "%s/lib/libpython3.[0-9]*.dylib", base); /* uv */
  if (glob(pattern, 0, NULL, &found) == 0) {
    if (found.gl_pathc == 1) strlcpy(library, found.gl_pathv[0], size);
    globfree(&found);
  }
  return true;
}

static python_main load_python(const char *python) {
  char library[PATH_MAX];
  if (!find_library(python, library, sizeof library)) {
    syslog(LOG_ERR, "Lux cannot find Python at %s: %s", python, strerror(errno));
    return NULL;
  }
  void *handle = dlopen(library, RTLD_NOW | RTLD_GLOBAL);
  python_main run = handle ? (python_main)dlsym(handle, "Py_BytesMain") : NULL;
  if (!run) syslog(LOG_ERR, "Lux cannot load %s: %s", library, dlerror());
  return run;
}

static int run_display(int argc, char **argv) {
  /* argv[0] stays as launchd gave it: Python finds its environment from it, and
   * setproctitle cannot set the process title once it is replaced. */
  python_main run = load_python(argv[0]);
  if (run) return run(argc, argv);
  execv(argv[0], argv);
  syslog(LOG_ERR, "Lux cannot run %s: %s", argv[0], strerror(errno));
  alert(CFSTR("Lux cannot find its Python. Reinstall Lux, or move Lux to the Trash "
              "to remove it."));
  return 0; /* launchd restarts a job that exits with an error */
}

static bool launchctl(const char *verb, const char *target, const char *plist) {
  char *argv[] = {"launchctl", (char *)verb, (char *)target, (char *)plist, NULL};
  pid_t child;
  int status;
  int failure = posix_spawn(&child, "/bin/launchctl", NULL, NULL, argv, environ);
  if (failure) {
    syslog(LOG_ERR, "Lux cannot run launchctl: %s", strerror(failure));
    return false;
  }
  while (waitpid(child, &status, 0) < 0)
    if (errno != EINTR) return false;
  if (status == 0) return true;
  syslog(LOG_ERR, "launchctl %s %s failed with %d", verb, target,
         WIFEXITED(status) ? WEXITSTATUS(status) : -WTERMSIG(status));
  return false;
}

static int start_job(void) {
  char label[256], domain[32], job[300], plist[PATH_MAX];
  CFStringRef id = CFBundleGetIdentifier(CFBundleGetMainBundle());
  const char *home = getenv("HOME");
  if (!home || !id ||
      !CFStringGetCString(id, label, sizeof label, kCFStringEncodingUTF8)) {
    syslog(LOG_ERR, "Lux has no %s", home ? "bundle id" : "home folder");
    alert(CFSTR("Lux is damaged. In a terminal, run:\n\nlux display install"));
    return 1;
  }
  snprintf(domain, sizeof domain, "gui/%u", getuid());
  snprintf(job, sizeof job, "%s/%s", domain, label);
  snprintf(plist, sizeof plist, "%s/Library/LaunchAgents/%s.plist", home, label);

  if (launchctl("kickstart", job, NULL)) return 0;
  if (access(plist, F_OK) != 0) {
    alert(CFSTR("Its background service is not installed. In a terminal, run:\n\n"
                "lux display install"));
    return 1;
  }
  if (launchctl("bootstrap", domain, plist)) return 0;
  alert(CFSTR("macOS did not start its background service. In a terminal, run:\n\n"
              "lux display restart"));
  return 1;
}

/* Whether argv[0] names this program and not a Python. Running it as Python would
 * start this program again, without end. */
static bool is_launcher(const char *program) {
  char self[PATH_MAX];
  uint32_t size = sizeof self;
  struct stat ours, theirs;
  return _NSGetExecutablePath(self, &size) == 0 && stat(self, &ours) == 0 &&
         stat(program, &theirs) == 0 && ours.st_dev == theirs.st_dev &&
         ours.st_ino == theirs.st_ino;
}

int main(int argc, char **argv) {
  if (argc > 1 && !is_launcher(argv[0])) return run_display(argc, argv);
  return start_job();
}
