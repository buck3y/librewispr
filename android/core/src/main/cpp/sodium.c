// The few functions of libsodium that sync needs, for sotto/core/sync/Sodium.kt. Nothing is worked out here: each one hands bytes
// over and back. A result of null means that libsodium refused.
#include <jni.h>
#include <sodium.h>
#include <stdlib.h>
#include <string.h>

#define FN(type, name) JNIEXPORT type JNICALL Java_sotto_core_sync_Sodium_##name

// A copy of a Java array that is wiped before it is let go of.
typedef struct {
    unsigned char *at;
    size_t size;
} Bytes;

static Bytes take(JNIEnv *env, jbyteArray from) {
    Bytes b = {NULL, 0};
    if (!from) return b;
    b.size = (size_t) (*env)->GetArrayLength(env, from);
    b.at = malloc(b.size + 1); // never of size 0
    if (!b.at) abort();
    (*env)->GetByteArrayRegion(env, from, 0, (jsize) b.size, (jbyte *) b.at);
    return b;
}

static void drop(Bytes b) {
    if (b.at) sodium_memzero(b.at, b.size);
    free(b.at);
}

static Bytes make(size_t size) {
    Bytes b = {malloc(size + 1), size};
    if (!b.at) abort();
    return b;
}

// Gives it to Java and wipes it, or null if [ok] is false.
static jbyteArray give(JNIEnv *env, Bytes b, int ok) {
    jbyteArray out = ok ? (*env)->NewByteArray(env, (jsize) b.size) : NULL;
    if (out) (*env)->SetByteArrayRegion(env, out, 0, (jsize) b.size, (const jbyte *) b.at);
    drop(b);
    return out;
}

FN(jint, start)(JNIEnv *env, jobject self) {
    (void) env, (void) self;
    return sodium_init();
}

FN(jbyteArray, random)(JNIEnv *env, jobject self, jint size) {
    (void) self;
    Bytes out = make((size_t) size);
    randombytes_buf(out.at, out.size);
    return give(env, out, 1);
}

FN(jbyteArray, hash)(JNIEnv *env, jobject self, jbyteArray data_, jbyteArray key_) {
    (void) self;
    Bytes data = take(env, data_), key = take(env, key_), out = make(32);
    int ok = crypto_generichash(out.at, 32, data.at, data.size, key.size ? key.at : NULL, key.size) == 0;
    drop(data), drop(key);
    return give(env, out, ok);
}

FN(jbyteArray, derive)(JNIEnv *env, jobject self, jbyteArray key_, jlong n, jbyteArray label_) {
    (void) self;
    Bytes key = take(env, key_), label = take(env, label_), out = make(32);
    int ok = key.size == crypto_kdf_KEYBYTES && label.size == crypto_kdf_CONTEXTBYTES &&
             crypto_kdf_derive_from_key(out.at, 32, (uint64_t) n, (const char *) label.at, key.at) == 0;
    drop(key), drop(label);
    return give(env, out, ok);
}

FN(jbyteArray, lock)(JNIEnv *env, jobject self, jbyteArray key_, jbyteArray nonce_, jbyteArray plain_, jbyteArray bound_) {
    (void) self;
    Bytes key = take(env, key_), nonce = take(env, nonce_), plain = take(env, plain_), bound = take(env, bound_);
    Bytes out = make(plain.size + crypto_aead_xchacha20poly1305_ietf_ABYTES);
    int ok = key.size == crypto_aead_xchacha20poly1305_ietf_KEYBYTES && nonce.size == crypto_aead_xchacha20poly1305_ietf_NPUBBYTES &&
             crypto_aead_xchacha20poly1305_ietf_encrypt(out.at, NULL, plain.at, plain.size, bound.at, bound.size, NULL, nonce.at, key.at) == 0;
    drop(key), drop(nonce), drop(plain), drop(bound);
    return give(env, out, ok);
}

FN(jbyteArray, unlock)(JNIEnv *env, jobject self, jbyteArray key_, jbyteArray nonce_, jbyteArray locked_, jbyteArray bound_) {
    (void) self;
    Bytes key = take(env, key_), nonce = take(env, nonce_), locked = take(env, locked_), bound = take(env, bound_);
    int ok = key.size == crypto_aead_xchacha20poly1305_ietf_KEYBYTES && nonce.size == crypto_aead_xchacha20poly1305_ietf_NPUBBYTES &&
             locked.size >= crypto_aead_xchacha20poly1305_ietf_ABYTES;
    Bytes out = make(ok ? locked.size - crypto_aead_xchacha20poly1305_ietf_ABYTES : 0);
    ok = ok && crypto_aead_xchacha20poly1305_ietf_decrypt(out.at, NULL, NULL, locked.at, locked.size, bound.at, bound.size, nonce.at, key.at) == 0;
    drop(key), drop(nonce), drop(locked), drop(bound);
    return give(env, out, ok);
}

// The public half of a signing key.
FN(jbyteArray, signPublic)(JNIEnv *env, jobject self, jbyteArray seed_) {
    (void) self;
    Bytes seed = take(env, seed_), out = make(crypto_sign_PUBLICKEYBYTES), secret = make(crypto_sign_SECRETKEYBYTES);
    int ok = seed.size == crypto_sign_SEEDBYTES && crypto_sign_seed_keypair(out.at, secret.at, seed.at) == 0;
    drop(seed), drop(secret);
    return give(env, out, ok);
}

FN(jbyteArray, sign)(JNIEnv *env, jobject self, jbyteArray seed_, jbyteArray message_) {
    (void) self;
    Bytes seed = take(env, seed_), message = take(env, message_), out = make(crypto_sign_BYTES), secret = make(crypto_sign_SECRETKEYBYTES);
    unsigned char public[crypto_sign_PUBLICKEYBYTES];
    int ok = seed.size == crypto_sign_SEEDBYTES && crypto_sign_seed_keypair(public, secret.at, seed.at) == 0 &&
             crypto_sign_detached(out.at, NULL, message.at, message.size, secret.at) == 0;
    drop(seed), drop(message), drop(secret);
    return give(env, out, ok);
}

FN(jboolean, verify)(JNIEnv *env, jobject self, jbyteArray public_, jbyteArray message_, jbyteArray signature_) {
    (void) self;
    Bytes public = take(env, public_), message = take(env, message_), signature = take(env, signature_);
    int ok = public.size == crypto_sign_PUBLICKEYBYTES && signature.size == crypto_sign_BYTES &&
             crypto_sign_verify_detached(signature.at, message.at, message.size, public.at) == 0;
    drop(public), drop(message), drop(signature);
    return ok ? JNI_TRUE : JNI_FALSE;
}

// The public half of a key for receiving.
FN(jbyteArray, boxPublic)(JNIEnv *env, jobject self, jbyteArray secret_) {
    (void) self;
    Bytes secret = take(env, secret_), out = make(crypto_scalarmult_BYTES);
    int ok = secret.size == crypto_scalarmult_SCALARBYTES && crypto_scalarmult_base(out.at, secret.at) == 0;
    drop(secret);
    return give(env, out, ok);
}

// X25519. Null for a public key that would make the result the same whatever the secret is.
FN(jbyteArray, agree)(JNIEnv *env, jobject self, jbyteArray secret_, jbyteArray public_) {
    (void) self;
    Bytes secret = take(env, secret_), public = take(env, public_), out = make(crypto_scalarmult_BYTES);
    int ok = secret.size == crypto_scalarmult_SCALARBYTES && public.size == crypto_scalarmult_BYTES &&
             crypto_scalarmult(out.at, secret.at, public.at) == 0;
    drop(secret), drop(public);
    return give(env, out, ok);
}

FN(jbyteArray, sealTo)(JNIEnv *env, jobject self, jbyteArray public_, jbyteArray message_) {
    (void) self;
    Bytes public = take(env, public_), message = take(env, message_), out = make(message.size + crypto_box_SEALBYTES);
    int ok = public.size == crypto_box_PUBLICKEYBYTES && crypto_box_seal(out.at, message.at, message.size, public.at) == 0;
    drop(public), drop(message);
    return give(env, out, ok);
}

FN(jbyteArray, openSealed)(JNIEnv *env, jobject self, jbyteArray public_, jbyteArray secret_, jbyteArray sealed_) {
    (void) self;
    Bytes public = take(env, public_), secret = take(env, secret_), sealed = take(env, sealed_);
    int ok = public.size == crypto_box_PUBLICKEYBYTES && secret.size == crypto_box_SECRETKEYBYTES && sealed.size >= crypto_box_SEALBYTES;
    Bytes out = make(ok ? sealed.size - crypto_box_SEALBYTES : 0);
    ok = ok && crypto_box_seal_open(out.at, sealed.at, sealed.size, public.at, secret.at) == 0;
    drop(public), drop(secret), drop(sealed);
    return give(env, out, ok);
}
