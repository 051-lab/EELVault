# Applies the Kotlin/UI half of the "minimum/linear phase toggle" feature
# (upstream 7c61e8a + c45ac38 + 8d48e51, ported to the fork's 2.5.1 line).
# The C++ half is already in the fork's working tree.
#
# Usage: python patches/v4a-eq-phase-mode.py
# Safe: each replacement must match exactly once; otherwise it aborts.

import io
import sys

REPO = r"C:/Users/soloa/Documents/RootlessJamesDSP-Dev/RootlessJamesDSP-ViPER4Android"

OPS = []


def add(path, old, new):
    OPS.append((path, old, new, False))


def add_all(path, old, new, count):
    OPS.append((path, old, new, True, count))


# 1. JamesDspWrapper.kt - external JNI declaration
add(
    r"app/src/main/java/me/timschneeberger/rootlessjamesdsp/interop/JamesDspWrapper.kt",
    "    external fun setConvolver(self: JamesDspHandle, enable: Boolean, impulseResponse: FloatArray, irChannels: Int, irFrames: Int): Boolean\n"
    "    external fun setGraphicEq(self: JamesDspHandle, enable: Boolean, graphicEq: String): Boolean",
    "    external fun setConvolver(self: JamesDspHandle, enable: Boolean, impulseResponse: FloatArray, irChannels: Int, irFrames: Int): Boolean\n"
    "    external fun setEqPhaseMode(self: JamesDspHandle, linearPhase: Boolean): Boolean\n"
    "    external fun setGraphicEq(self: JamesDspHandle, enable: Boolean, graphicEq: String): Boolean",
)

# 2. JamesDspBaseEngine.kt - read the pref
add(
    r"app/src/main/java/me/timschneeberger/rootlessjamesdsp/interop/JamesDspBaseEngine.kt",
    "            cache.select(Constants.PREF_GEQ)\n"
    "            val geqEnabled = cache.get(R.string.key_geq_enable, false)\n"
    "            val geqBands = cache.get(R.string.key_geq_nodes, Constants.DEFAULT_GEQ_INTERNAL)",
    "            cache.select(Constants.PREF_GEQ)\n"
    "            val geqEnabled = cache.get(R.string.key_geq_enable, false)\n"
    "            val geqLinearPhase = cache.get(R.string.key_geq_linear_phase, false)\n"
    "            val geqBands = cache.get(R.string.key_geq_nodes, Constants.DEFAULT_GEQ_INTERNAL)",
)

# 3. JamesDspBaseEngine.kt - apply phase mode before re-sending EQ nodes
add(
    r"app/src/main/java/me/timschneeberger/rootlessjamesdsp/interop/JamesDspBaseEngine.kt",
    "                    Constants.PREF_GEQ -> setGraphicEqCombined(geqEnabled, geqBands, peqEnabled, peqBandsStr, peqPreamp)\n"
    "                    Constants.PREF_PEQ -> setGraphicEqCombined(geqEnabled, geqBands, peqEnabled, peqBandsStr, peqPreamp)",
    "                    Constants.PREF_GEQ -> {\n"
    "                        // Phase mode first: it rebuilds the coefficient\n"
    "                        // generator, so the nodes must be re-sent after it.\n"
    "                        setEqPhaseMode(geqLinearPhase)\n"
    "                        setGraphicEqCombined(geqEnabled, geqBands, peqEnabled, peqBandsStr, peqPreamp)\n"
    "                    }\n"
    "                    Constants.PREF_PEQ -> {\n"
    "                        setEqPhaseMode(geqLinearPhase)\n"
    "                        setGraphicEqCombined(geqEnabled, geqBands, peqEnabled, peqBandsStr, peqPreamp)\n"
    "                    }",
)

# 4. JamesDspBaseEngine.kt - abstract declaration
add(
    r"app/src/main/java/me/timschneeberger/rootlessjamesdsp/interop/JamesDspBaseEngine.kt",
    "    abstract fun setOutputControl(threshold: Float, release: Float, postGain: Float, limiterMode: Int = 0): Boolean",
    "    abstract fun setEqPhaseMode(linearPhase: Boolean): Boolean\n"
    "    abstract fun setOutputControl(threshold: Float, release: Float, postGain: Float, limiterMode: Int = 0): Boolean",
)

# 5. JamesDspLocalEngine.kt - local impl
add(
    r"app/src/main/java/me/timschneeberger/rootlessjamesdsp/interop/JamesDspLocalEngine.kt",
    "    override fun setGraphicEqInternal(enable: Boolean, bands: String): Boolean {\n"
    "        return JamesDspWrapper.setGraphicEq(handle, enable, bands)\n"
    "    }",
    "    override fun setEqPhaseMode(linearPhase: Boolean): Boolean =\n"
    "        JamesDspWrapper.setEqPhaseMode(handle, linearPhase)\n"
    "\n"
    "    override fun setGraphicEqInternal(enable: Boolean, bands: String): Boolean {\n"
    "        return JamesDspWrapper.setGraphicEq(handle, enable, bands)\n"
    "    }",
)

# 6. JamesDspRemoteEngine.kt - remote engine no-op
add(
    r"app/src/main/java/me/timschneeberger/rootlessjamesdsp/interop/JamesDspRemoteEngine.kt",
    "    override fun setGraphicEqInternal(enable: Boolean, bands: String): Boolean {\n"
    "        val prevCrc = this.graphicEqHash",
    "    override fun setEqPhaseMode(linearPhase: Boolean): Boolean = true\n"
    "\n"
    "    override fun setGraphicEqInternal(enable: Boolean, bands: String): Boolean {\n"
    "        val prevCrc = this.graphicEqHash",
)

# 7. keys.xml
add(
    r"app/src/main/res/values/keys.xml",
    '    <string name="key_geq_enable" translatable="false">geq_enable</string>\n'
    '    <string name="key_geq_nodes" translatable="false">geq_nodes</string>',
    '    <string name="key_geq_linear_phase" translatable="false">geq_linear_phase</string>\n'
    '    <string name="key_geq_enable" translatable="false">geq_enable</string>\n'
    '    <string name="key_geq_nodes" translatable="false">geq_nodes</string>',
)

# 8. strings.xml
add(
    r"app/src/main/res/values/strings.xml",
    '    <string name="limiter_mode_viper">ViPER classic (V4A)</string>\n'
    '    <string name="theme_v4a_classic">ViPER4Android classic</string>',
    '    <string name="limiter_mode_viper">ViPER classic (V4A)</string>\n'
    '    <string name="geq_linear_phase">Linear phase</string>\n'
    '    <string name="geq_linear_phase_summary">Symmetric filters with constant group delay. Off uses minimum phase, which adds no latency and is usually the better choice for listening.</string>\n'
    '    <string name="theme_v4a_classic">ViPER4Android classic</string>',
)

# 9. dsp_graphiceq_preferences.xml - add the toggle inside the switch group
add(
    r"app/src/main/res/xml/dsp_graphiceq_preferences.xml",
    '        <me.timschneeberger.rootlessjamesdsp.preference.GraphicEqualizerPreference\n'
    '            android:key="@string/key_geq_nodes"\n'
    '            android:defaultValue="GraphicEQ: "\n'
    '            android:dialogTitle="@string/geq_nodes"\n'
    '            android:title="@string/geq_nodes"\n'
    '            app:iconSpaceReserved="false"/>\n'
    '    </me.timschneeberger.rootlessjamesdsp.preference.SwitchPreferenceGroup>',
    '        <me.timschneeberger.rootlessjamesdsp.preference.GraphicEqualizerPreference\n'
    '            android:key="@string/key_geq_nodes"\n'
    '            android:defaultValue="GraphicEQ: "\n'
    '            android:dialogTitle="@string/geq_nodes"\n'
    '            android:title="@string/geq_nodes"\n'
    '            app:iconSpaceReserved="false"/>\n'
    '        <me.timschneeberger.rootlessjamesdsp.preference.MaterialSwitchPreference\n'
    '            android:key="@string/key_geq_linear_phase"\n'
    '            android:title="@string/geq_linear_phase"\n'
    '            android:summary="@string/geq_linear_phase_summary"\n'
    '            android:defaultValue="false"\n'
    '            app:allowDividerAbove="false"\n'
    '            app:iconSpaceReserved="false" />\n'
    '    </me.timschneeberger.rootlessjamesdsp.preference.SwitchPreferenceGroup>',
)

# 10. dsp_paramatric_eq_preferences.xml - add the toggle, plus section_info stays
add(
    r"app/src/main/res/xml/dsp_parametriceq_preferences.xml",
    '        <me.timschneeberger.rootlessjamesdsp.preference.ParametricEqualizerPreference\n'
    '            android:key="@string/key_peq_bands"\n'
    '            android:defaultValue="PEQ: "\n'
    '            android:dialogTitle="@string/peq_bands"\n'
    '            android:title="@string/peq_bands"\n'
    '            app:iconSpaceReserved="false"/>\n'
    '    </me.timschneeberger.rootlessjamesdsp.preference.SwitchPreferenceGroup>',
    '        <me.timschneeberger.rootlessjamesdsp.preference.ParametricEqualizerPreference\n'
    '            android:key="@string/key_peq_bands"\n'
    '            android:defaultValue="PEQ: "\n'
    '            android:dialogTitle="@string/peq_bands"\n'
    '            android:title="@string/peq_bands"\n'
    '            app:iconSpaceReserved="false"/>\n'
    '        <me.timschneeberger.rootlessjamesdsp.preference.MaterialSwitchPreference\n'
    '            android:key="@string/key_geq_linear_phase"\n'
    '            android:title="@string/geq_linear_phase"\n'
    '            android:summary="@string/geq_linear_phase_summary"\n'
    '            android:defaultValue="false"\n'
    '            app:allowDividerAbove="false"\n'
    '            app:iconSpaceReserved="false" />\n'
    '    </me.timschneeberger.rootlessjamesdsp.preference.SwitchPreferenceGroup>',
)


def main():
    for op in OPS:
        path, old, new = op[0], op[1], op[2]
        full = REPO + "/" + path.replace("\\", "/")
        with io.open(full, "r", encoding="utf-8", newline="") as f:
            content = f.read()
        crlf = "\r\n" in content
        old_n = old.replace("\n", "\r\n") if crlf else old
        new_n = new.replace("\n", "\r\n") if crlf else new
        count = content.count(old_n)
        if count != 1:
            print("FAIL %s: expected 1 occurrence of marker, found %d" % (path, count))
            sys.exit(1)
        content = content.replace(old_n, new_n)
        with io.open(full, "w", encoding="utf-8", newline="") as f:
            f.write(content)
        print("OK   %s" % path)
    print("All edits applied.")


if __name__ == "__main__":
    main()