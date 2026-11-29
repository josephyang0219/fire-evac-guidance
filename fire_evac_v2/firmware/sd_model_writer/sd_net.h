#pragma once
#ifdef __cplusplus
extern "C" {
#endif
int sd_open(const char*, int, const char*);
int sd_read(int, void*, int);
void sd_close(int);
#ifdef __cplusplus
}
#endif
