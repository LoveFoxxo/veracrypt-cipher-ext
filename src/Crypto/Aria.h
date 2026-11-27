/* ARIA-256 primitive used by VeraCrypt XTS. */
#ifndef VC_ARIA_H
#define VC_ARIA_H

#include "Common/Tcdefs.h"
#include "config.h"

#ifdef __cplusplus
extern "C" {
#endif

#define ARIA_BLOCK_SIZE 16
#define ARIA_MAX_ROUNDS 16

typedef struct
{
    unsigned char nr;
    uint32 rk[ARIA_MAX_ROUNDS + 1][ARIA_BLOCK_SIZE / 4];
} aria_context;

typedef struct
{
    CRYPTOPP_ALIGN_DATA(16) aria_context enc;
    CRYPTOPP_ALIGN_DATA(16) aria_context dec;
} aria_kds;

#define ARIA_KS (sizeof (aria_kds))

int aria_set_key (const uint8 *key, aria_kds *kds);
void aria_encrypt_block (uint8 *out, const uint8 *in, aria_kds *kds);
void aria_decrypt_block (uint8 *out, const uint8 *in, aria_kds *kds);
void aria_encrypt_blocks (uint8 *out, const uint8 *in, size_t blocks, aria_kds *kds);
void aria_decrypt_blocks (uint8 *out, const uint8 *in, size_t blocks, aria_kds *kds);

#ifdef __cplusplus
}
#endif
#endif
