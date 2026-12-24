package sotto.core.sync

/**
 * The functions of [libsodium](https://doc.libsodium.org) that sync is made of: src/main/cpp/sodium.c. Null as a result means
 * that libsodium refused: a wrong size, a wrong key, or something that was changed. [Sealed.kt][Keys] puts them together.
 */
object Sodium {
    init {
        System.loadLibrary("sotto-sodium")
        check(start() >= 0) { "libsodium doesn't start" }
    }

    private external fun start(): Int
    external fun random(size: Int): ByteArray
    /** crypto_generichash with 32 bytes of output. An empty [key] is none. */
    external fun hash(data: ByteArray, key: ByteArray): ByteArray?
    /** crypto_kdf_derive_from_key with 32 bytes of output. */
    external fun derive(key: ByteArray, n: Long, label: ByteArray): ByteArray?
    /** XChaCha20-Poly1305, the IETF variant. */
    external fun lock(key: ByteArray, nonce: ByteArray, plain: ByteArray, bound: ByteArray): ByteArray?
    external fun unlock(key: ByteArray, nonce: ByteArray, locked: ByteArray, bound: ByteArray): ByteArray?
    /** Ed25519. */
    external fun signPublic(seed: ByteArray): ByteArray?
    external fun sign(seed: ByteArray, message: ByteArray): ByteArray?
    external fun verify(public: ByteArray, message: ByteArray, signature: ByteArray): Boolean
    /** X25519. */
    external fun boxPublic(secret: ByteArray): ByteArray?
    external fun agree(secret: ByteArray, public: ByteArray): ByteArray?
    /** crypto_box_seal: for one receiver, from nobody in particular. */
    external fun sealTo(public: ByteArray, message: ByteArray): ByteArray?
    external fun openSealed(public: ByteArray, secret: ByteArray, sealed: ByteArray): ByteArray?
}
