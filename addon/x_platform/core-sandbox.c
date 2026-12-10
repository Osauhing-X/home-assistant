/* Confine Workspace to its own data and runtime files, not HA's config mount. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/landlock.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <unistd.h>

#define READ_TREE (LANDLOCK_ACCESS_FS_READ_FILE | LANDLOCK_ACCESS_FS_READ_DIR | LANDLOCK_ACCESS_FS_EXECUTE)
#define WRITE_TREE (LANDLOCK_ACCESS_FS_WRITE_FILE | LANDLOCK_ACCESS_FS_REMOVE_DIR | LANDLOCK_ACCESS_FS_REMOVE_FILE | LANDLOCK_ACCESS_FS_MAKE_DIR | LANDLOCK_ACCESS_FS_MAKE_REG | LANDLOCK_ACCESS_FS_MAKE_SOCK | LANDLOCK_ACCESS_FS_MAKE_FIFO | LANDLOCK_ACCESS_FS_MAKE_SYM | LANDLOCK_ACCESS_FS_REFER | LANDLOCK_ACCESS_FS_TRUNCATE)
static void fail(const char *where) { perror(where); exit(78); }

static void allow(int fd, const char *path, uint64_t access, int optional) {
    int rule_fd = open(path, O_PATH | O_CLOEXEC);
    if (rule_fd < 0 && optional && errno == ENOENT) return;
    if (rule_fd < 0) fail(path);
    struct landlock_path_beneath_attr rule = { .allowed_access = access, .parent_fd = rule_fd };
    if (syscall(SYS_landlock_add_rule, fd, LANDLOCK_RULE_PATH_BENEATH, &rule, 0) < 0) fail(path);
    close(rule_fd);
}

int main(int argc, char **argv) {
    if (argc < 2 || geteuid() == 0) { fputs("Workspace sandbox requires a non-root command.\n", stderr); return 78; }
    int abi = syscall(SYS_landlock_create_ruleset, NULL, 0, LANDLOCK_CREATE_RULESET_VERSION);
    if (abi < 3) { fputs("Workspace was not started: the host must support Landlock ABI 3+.\n", stderr); return 78; }
    struct landlock_ruleset_attr rules = { .handled_access_fs = READ_TREE | WRITE_TREE | LANDLOCK_ACCESS_FS_MAKE_CHAR | LANDLOCK_ACCESS_FS_MAKE_BLOCK };
    int fd = syscall(SYS_landlock_create_ruleset, &rules, sizeof(rules), 0);
    if (fd < 0) fail("create Workspace filesystem policy");
    for (const char **p = (const char *[]){"/app", "/usr", "/bin", "/lib", "/etc", NULL}; *p; p++) allow(fd, *p, READ_TREE, 0);
    allow(fd, "/lib64", READ_TREE, 1);
    allow(fd, "/tmp", READ_TREE | WRITE_TREE, 0);
    allow(fd, "/data/workspace", READ_TREE | WRITE_TREE, 0);
    allow(fd, "/dev/null", LANDLOCK_ACCESS_FS_READ_FILE | LANDLOCK_ACCESS_FS_WRITE_FILE, 0);
    allow(fd, "/dev/urandom", LANDLOCK_ACCESS_FS_READ_FILE, 0);
    allow(fd, "/dev/random", LANDLOCK_ACCESS_FS_READ_FILE, 0);
    allow(fd, "/proc/self", READ_TREE, 1);
    allow(fd, "/proc/meminfo", LANDLOCK_ACCESS_FS_READ_FILE, 1);
    allow(fd, "/proc/cpuinfo", LANDLOCK_ACCESS_FS_READ_FILE, 1);
    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) < 0) fail("lock privileges");
    if (syscall(SYS_landlock_restrict_self, fd, 0) < 0) fail("restrict Workspace filesystem");
    close(fd);
    execvp(argv[1], argv + 1);
    fail("start Workspace");
}
