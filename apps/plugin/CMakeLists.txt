cmake_minimum_required(VERSION 3.22)
project(APPMOStudio VERSION 1.1.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

include(FetchContent)

# Fetch JUCE 8 (requires network on first configure, or pass -DFETCHCONTENT_SOURCE_DIR_JUCE=/path/to/JUCE)
FetchContent_Declare(
    JUCE
    GIT_REPOSITORY https://github.com/juce-framework/JUCE.git
    GIT_TAG 8.0.4
    GIT_SHALLOW TRUE
)
FetchContent_MakeAvailable(JUCE)

set(APPMO_WEB_DIST_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../web/dist" CACHE PATH "Path to Vite static SPA dist/")
option(APPMO_EMBED_WEB_DIST "Pack apps/web/dist into JUCE BinaryData for single-file self-contained plugin builds" OFF)

set(APPMO_HAS_EMBEDDED_WEB_DIST 0)
if(APPMO_EMBED_WEB_DIST)
    if(NOT EXISTS "${APPMO_WEB_DIST_DIR}/index.html")
        message(FATAL_ERROR "APPMO_EMBED_WEB_DIST=ON requires built SPA at '${APPMO_WEB_DIST_DIR}/index.html'. Run 'pnpm --dir apps/web run build' first.")
    endif()
    set(APPMO_WEB_DIST_ZIP "${CMAKE_CURRENT_BINARY_DIR}/web_dist.zip")
    execute_process(
        COMMAND "${CMAKE_COMMAND}" -E tar cf "${APPMO_WEB_DIST_ZIP}" --format=zip .
        WORKING_DIRECTORY "${APPMO_WEB_DIST_DIR}"
        RESULT_VARIABLE APPMO_ZIP_RESULT
    )
    if(NOT APPMO_ZIP_RESULT EQUAL 0)
        message(FATAL_ERROR "Failed to archive '${APPMO_WEB_DIST_DIR}' into '${APPMO_WEB_DIST_ZIP}' (exit ${APPMO_ZIP_RESULT}).")
    endif()
    juce_add_binary_data(APPMOStudioWebAssets
        NAMESPACE APPMOStudioWebAssets
        HEADER_NAME "APPMOStudioWebAssets.h"
        SOURCES "${APPMO_WEB_DIST_ZIP}"
    )
    set(APPMO_HAS_EMBEDDED_WEB_DIST 1)
endif()

juce_add_plugin(APPMOStudio
    COMPANY_NAME "APPMO Studio"
    BUNDLE_ID "com.appmostudio.plugin"
    IS_SYNTH FALSE
    NEEDS_MIDI_INPUT TRUE
    NEEDS_MIDI_OUTPUT TRUE
    IS_MIDI_EFFECT FALSE
    EDITOR_WANTS_KEYBOARD_FOCUS TRUE
    COPY_PLUGIN_AFTER_BUILD TRUE
    PLUGIN_MANUFACTURER_CODE Apmo
    PLUGIN_CODE Aps1
    FORMATS AU VST3 Standalone
    PRODUCT_NAME "APPMO Studio"
)

target_sources(APPMOStudio
    PRIVATE
        Source/PluginProcessor.h
        Source/PluginProcessor.cpp
        Source/PluginEditor.h
        Source/PluginEditor.cpp
)

target_compile_definitions(APPMOStudio
    PUBLIC
        JUCE_WEB_BROWSER=1
        JUCE_USE_CURL=0
        JUCE_VST3_CAN_REPLACE_VST2=0
        JUCE_USE_WIN_WEBVIEW2_WITH_STATIC_LINKING=1
        APPMO_WEB_DIST_DIR="${APPMO_WEB_DIST_DIR}"
        APPMO_HAS_EMBEDDED_WEB_DIST=${APPMO_HAS_EMBEDDED_WEB_DIST}
)

target_link_libraries(APPMOStudio
    PRIVATE
        juce::juce_audio_utils
        juce::juce_gui_extra
    PUBLIC
        juce::juce_recommended_config_flags
        juce::juce_recommended_lto_flags
        juce::juce_recommended_warning_flags
)

if(APPMO_HAS_EMBEDDED_WEB_DIST)
    target_link_libraries(APPMOStudio PRIVATE APPMOStudioWebAssets)
endif()
