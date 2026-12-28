#define _POSIX_C_SOURCE 200809L
#include <fcntl.h>
#include <linux/input.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

static int open_taptic(void)
{
	FILE *f = fopen("/proc/bus/input/devices", "r");
	if (!f)
		return -1;
	char line[256], path[64] = {0};
	int matched = 0;
	while (fgets(line, sizeof(line), f)) {
		if (line[0] == '\n') {
			matched = 0;
			continue;
		}
		if (strstr(line, "Name=\"xr-taptic-engine\""))
			matched = 1;
		if (matched && strncmp(line, "H: Handlers=", 12) == 0) {
			char *ev = strstr(line, "event");
			if (ev) {
				int num = -1;
				if (sscanf(ev, "event%d", &num) == 1 && num >= 0) {
					snprintf(path, sizeof(path), "/dev/input/event%d", num);
					break;
				}
			}
		}
	}
	fclose(f);
	return path[0] ? open(path, O_RDWR) : -1;
}

int main(void)
{
	int fd = open_taptic();
	if (fd < 0)
		return 0;
	struct ff_effect eff;
	memset(&eff, 0, sizeof(eff));
	eff.type = FF_RUMBLE;
	eff.id = -1;
	eff.replay.length = 12;
	eff.u.rumble.strong_magnitude = 0x8000;
	eff.u.rumble.weak_magnitude = 0x8000;
	if (ioctl(fd, EVIOCSFF, &eff) >= 0) {
		struct input_event play;
		memset(&play, 0, sizeof(play));
		play.type = EV_FF;
		play.code = (unsigned short)eff.id;
		play.value = 1;
		if (write(fd, &play, sizeof(play)) > 0) {
			struct timespec ts = {0, 20000000};
			nanosleep(&ts, NULL);
		}
		ioctl(fd, EVIOCRMFF, eff.id);
	}
	close(fd);
	return 0;
}
