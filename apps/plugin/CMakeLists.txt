cmake_minimum_required(VERSION 3.22)
project(APPMOStudio VERSION 1.1.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

include(FetchContent)

# On Windows, JUCE_USE_WIN_WEBVIEW2_WITH_STATIC_LINKING=1 requires the Microsoft.Web.WebView2 NuGet package.
# Provision it BEFORE FetchContent_MakeAvailable(JUCE) so JUCE's juce_gui_extra picks up JUCE_WEBVIEW2_PACKAGE_LOCATION.
if(WIN32 AND NOT DEFINED JUCE_WEBVIEW2_PACKAGE_LOCATION)
    set(APPMO_WEBVIEW2_VERSION "1.0.2903.40")
    set(APPMO_WEBVIEW2_DIR "${CMAKE_CURRENT_BINARY_DIR}/_deps/webview2-${APPMO_WEBVIEW2_VERSION}")
    set(APPMO_WEBVIEW2_NUPKG "${CMAKE_CURRENT_BINARY_DIR}/_deps/Microsoft.Web.WebView2.${APPMO_WEBVIEW2_VERSION}.nupkg")
    if(NOT EXISTS "${APPMO_WEBVIEW2_DIR}/build/native/include/WebView2.h")
        file(MAKE_DIRECTORY "${APPMO_WEBVIEW2_DIR}")
        if(NOT EXISTS "${APPMO_WEBVIEW2_NUPKG}")
            message(STATUS "Downloading Microsoft.Web.WebView2 ${APPMO_WEBVIEW2_VERSION} NuGet package...")
            file(DOWNLOAD
                "https://www.nuget.org/api/v2/package/Microsoft.Web.WebView2/${APPMO_WEBVIEW2_VERSION}"
                "${APPMO_WEBVIEW2_NUPKG}"
                SHOW_PROGRESS
                STATUS APPMO_WV2_DL_STATUS
            )
            list(GET APPMO_WV2_DL_STATUS 0 APPMO_WV2_DL_CODE)
            if(NOT APPMO_WV2_DL_CODE EQUAL 0)
                message(FATAL_ERROR "Failed to download Microsoft.Web.WebView2 NuGet package: ${APPMO_WV2_DL_STATUS}")
            endif()
        endif()
        file(ARCHIVE_EXTRACT INPUT "${APPMO_WEBVIEW2_NUPKG}" DESTINATION "${APPMO_WEBVIEW2_DIR}")
    endif()
    set(JUCE_WEBVIEW2_PACKAGE_LOCATION "${APPMO_WEBVIEW2_DIR}" CACHE PATH "Path to extracted Microsoft.Web.WebView2 package" FORCE)
endif()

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
option(APPMO_COPY_PLUGIN_AFTER_BUILD "Copy built plugin artefacts into system VST3/AU folders after build" OFF)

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
    if(MSVC)
        target_compile_options(APPMOStudioWebAssets PRIVATE /bigobj)
    endif()
    set(APPMO_HAS_EMBEDDED_WEB_DIST 1)
endif()

juce_add_plugin(APPMOStudio
    COMPANY_NAME "APPMO Studio"
    BUNDLE_ID "com.appmostudio.plugin"
    IS_SYNTH TRUE
    NEEDS_MIDI_INPUT TRUE
    NEEDS_MIDI_OUTPUT TRUE
    IS_MIDI_EFFECT FALSE
    EDITOR_WANTS_KEYBOARD_FOCUS TRUE
    COPY_PLUGIN_AFTER_BUILD ${APPMO_COPY_PLUGIN_AFTER_BUILD}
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

if(WIN32)
    set(APPMO_WEBVIEW2_ARCH "x64")
    if(CMAKE_SYSTEM_PROCESSOR MATCHES "ARM64|arm64")
        set(APPMO_WEBVIEW2_ARCH "arm64")
    elseif(CMAKE_SIZEOF_VOID_P EQUAL 4)
        set(APPMO_WEBVIEW2_ARCH "x86")
    endif()
    target_include_directories(APPMOStudio
        PUBLIC
            "${JUCE_WEBVIEW2_PACKAGE_LOCATION}/build/native/include"
    )
    target_link_libraries(APPMOStudio
        PUBLIC
            "${JUCE_WEBVIEW2_PACKAGE_LOCATION}/build/native/${APPMO_WEBVIEW2_ARCH}/WebView2LoaderStatic.lib"
    )
endif()

if(APPMO_HAS_EMBEDDED_WEB_DIST)
    target_link_libraries(APPMOStudio PRIVATE APPMOStudioWebAssets)
endif()
