package sotto.core

import java.io.File

const val ONE_IN = 1

/** As android.icu.text.IDNA does it on a phone. */
fun useNames() {
    val idna = com.ibm.icu.text.IDNA.getUTS46Instance(com.ibm.icu.text.IDNA.NONTRANSITIONAL_TO_ASCII or com.ibm.icu.text.IDNA.CHECK_BIDI or com.ibm.icu.text.IDNA.CHECK_CONTEXTJ)
    sotto.core.sync.networkName = { name ->
        val info = com.ibm.icu.text.IDNA.Info()
        idna.nameToASCII(name, StringBuilder(), info).toString().takeUnless { info.hasErrors() }
    }
}

fun testData(name: String): ByteArray = File(System.getProperty("sotto.testdata"), name).readBytes()
