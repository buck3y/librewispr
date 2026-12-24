#include <jni.h>

#include "writer.h"

// Text travels as UTF-8 bytes: Java's own C strings can't hold every character.
namespace {
std::string text(JNIEnv * env, jbyteArray from) {
    std::string out(size_t(env->GetArrayLength(from)), '\0');
    env->GetByteArrayRegion(from, 0, jsize(out.size()), reinterpret_cast<jbyte *>(out.data()));
    return out;
}

jbyteArray bytes(JNIEnv * env, const std::string & from) {
    jbyteArray out = env->NewByteArray(jsize(from.size()));
    if (out) env->SetByteArrayRegion(out, 0, jsize(from.size()), reinterpret_cast<const jbyte *>(from.data()));
    return out;
}

Writer * writer(jlong handle) { return reinterpret_cast<Writer *>(handle); }
}

extern "C" {
JNIEXPORT jbyteArray JNICALL Java_sotto_android_Engine_choose(JNIEnv * env, jclass, jobjectArray names) {
    std::vector<std::string> all;
    for (jsize i = 0; i < env->GetArrayLength(names); i++) {
        auto name = static_cast<jbyteArray>(env->GetObjectArrayElement(names, i));
        all.push_back(text(env, name));
        env->DeleteLocalRef(name);
    }
    return bytes(env, Writer::choose(all));
}

JNIEXPORT jlong JNICALL Java_sotto_android_Engine_open(JNIEnv * env, jclass, jbyteArray file, jint threads, jboolean roomy) {
    auto * w = new Writer();
    w->arranged = roomy;
    if (w->open(text(env, file), threads)) return reinterpret_cast<jlong>(w);
    delete w;
    return 0;
}

JNIEXPORT void JNICALL Java_sotto_android_Engine_close(JNIEnv *, jclass, jlong handle) { delete writer(handle); }

JNIEXPORT jboolean JNICALL Java_sotto_android_Engine_prepare(JNIEnv * env, jclass, jlong handle, jbyteArray system) {
    return writer(handle)->prepare(text(env, system));
}

/** Null when there is no answer. `why` then says why, and `numbers` how long everything took. */
JNIEXPORT jbyteArray JNICALL Java_sotto_android_Engine_write(JNIEnv * env, jclass, jlong handle, jbyteArray system, jbyteArray more, jbyteArray user, jint most, jlong budget) {
    std::string answer;
    return writer(handle)->write(text(env, system), text(env, more), text(env, user), most, budget, answer) ? bytes(env, answer) : nullptr;
}

JNIEXPORT jbyteArray JNICALL Java_sotto_android_Engine_stats(JNIEnv * env, jclass, jlong handle) {
    const auto & s = writer(handle)->stats;
    char line[160];
    snprintf(line, sizeof(line), "%s|%d|%.0f|%d|%.0f|%d|%d", s.why, s.read, s.read_ms, s.written, s.write_ms, s.guessed, s.steps);
    return bytes(env, line);
}

JNIEXPORT void JNICALL Java_sotto_android_Engine_stop(JNIEnv *, jclass, jlong handle) { writer(handle)->stop(); }
}
