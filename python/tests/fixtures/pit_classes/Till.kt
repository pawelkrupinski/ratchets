// The fixture of test_pit_compiled.py: its compiled classes (classes/) and PIT 1.31.1's report over them (mutations.xml)
// are committed beside it. Rebuild both together (README.md here).
package sample.till

import kotlin.coroutines.intrinsics.COROUTINE_SUSPENDED

interface Bell {
    fun ring()
    suspend fun later()
    suspend fun name(suffix: String = ""): String
}

object Warnings {
    fun warn(message: String) = println(message)
}

class Till(private val bell: Bell) {
    // Unit returned as a constant, after a suspending call compared with the marker
    suspend fun close() {
        bell.later()
        bell.ring()
    }

    // a suspending function value: its invoke takes the continuation as a plain object
    suspend fun around(work: suspend () -> Unit) {
        work()
        bell.ring()
    }

    // what is returned comes from a local: it could be anything
    suspend fun owner(): String {
        val name = bell.name()
        bell.later()
        return name
    }

    // one path returns Unit, the other does not
    fun either(open: Boolean): Any? = if (open) Unit else "shut"

    // a person's comparison with the marker: no `dup` before it
    fun waiting(ask: () -> Any): Boolean {
        if (ask() === COROUTINE_SUSPENDED) return true
        return false
    }

    // a comparison of references that is no suspension check
    fun same(one: Any, other: Any): Boolean {
        if (one === other) return true
        return false
    }

    fun complain() {
        Warnings.warn("drawer left open")
        bell.ring()
    }
}
