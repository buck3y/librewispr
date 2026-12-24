package sotto.android

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import sotto.core.sync.Vault
import java.io.File
import java.io.FileOutputStream
import java.security.GeneralSecurityException
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * The keys for sync, in a file that only this phone can read: it's locked with a key in Android's keystore, which never comes out of there. The folder has to be one
 * that Android leaves out of backups. Only while syncing are the keys in memory.
 */
class KeyVault(private val file: File) : Vault {
    private val store by lazy { KeyStore.getInstance("AndroidKeyStore").apply { load(null) } }

    /** Is there anything in it? Cheap. */
    val used get() = file.exists()

    private fun key(): SecretKey = store.getKey(ALIAS, null) as? SecretKey ?: KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").run {
        init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT).setKeySize(256)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build(),
        )
        generateKey()
    }

    override fun read(): ByteArray? {
        if (!used) return null
        val raw = file.readBytes()
        if (raw.size < NONCE) throw GeneralSecurityException("too short")
        return Cipher.getInstance(HOW).run {
            init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, raw, 0, NONCE))
            doFinal(raw, NONCE, raw.size - NONCE)
        }
    }

    /** The new one, or the old one if the phone stops halfway. */
    override fun write(secret: ByteArray) {
        val locked = Cipher.getInstance(HOW).run {
            init(Cipher.ENCRYPT_MODE, key())
            check(iv.size == NONCE)
            iv + doFinal(secret)
        }
        val new = File(file.path + ".new")
        FileOutputStream(new).use {
            it.write(locked)
            it.fd.sync()
        }
        check(new.renameTo(file)) { "can't write" }
    }

    override fun delete() {
        file.delete()
        File(file.path + ".new").delete()
        store.deleteEntry(ALIAS)
    }

    private companion object {
        const val ALIAS = "sotto-sync"
        const val HOW = "AES/GCM/NoPadding"
        const val NONCE = 12
    }
}
