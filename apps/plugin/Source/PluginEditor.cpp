#include "PluginEditor.h"

#if defined(APPMO_HAS_EMBEDDED_WEB_DIST) && APPMO_HAS_EMBEDDED_WEB_DIST
#include "APPMOStudioWebAssets.h"
#endif

namespace
{
juce::String mimeTypeForExtension(const juce::String& ext)
{
    const auto lower = ext.toLowerCase();
    if (lower == ".html") return "text/html; charset=utf-8";
    if (lower == ".js" || lower == ".mjs") return "application/javascript; charset=utf-8";
    if (lower == ".css") return "text/css; charset=utf-8";
    if (lower == ".json") return "application/json; charset=utf-8";
    if (lower == ".svg") return "image/svg+xml";
    if (lower == ".png") return "image/png";
    if (lower == ".wasm") return "application/wasm";
    if (lower == ".sf3" || lower == ".sf2") return "application/octet-stream";
    return "application/octet-stream";
}

juce::File resolveWebDistDir()
{
    const auto envDir = juce::SystemStats::getEnvironmentVariable("APPMO_WEB_DIST_DIR", "");
    if (envDir.isNotEmpty())
    {
        juce::File candidate(envDir);
        if (candidate.isDirectory())
            return candidate;
    }

    const auto exeSibling = juce::File::getSpecialLocation(juce::File::currentExecutableFile)
                                .getParentDirectory()
                                .getChildFile("web_dist");
    if (exeSibling.isDirectory())
        return exeSibling;

    return juce::File(APPMO_WEB_DIST_DIR);
}

juce::WebBrowserComponent::Options makeWebOptions(
    APPMOStudioAudioProcessorEditor* editor,
    std::function<std::optional<juce::WebBrowserComponent::Resource>(const juce::String&)> provider,
    std::function<void(const juce::var&)> onMidiDrag,
    std::function<void(const juce::var&)> onExportDisk,
    std::function<void(const juce::var&)> onRequestSync)
{
    juce::ignoreUnused(editor);
    auto opts = juce::WebBrowserComponent::Options {}
        .withNativeIntegrationEnabled()
        .withResourceProvider(std::move(provider))
        .withEventListener("startMidiDrag", std::move(onMidiDrag))
        .withEventListener("exportToDisk", std::move(onExportDisk))
        .withEventListener("requestDawSync", std::move(onRequestSync));

#if JUCE_WINDOWS
    opts = opts
        .withBackend(juce::WebBrowserComponent::Options::Backend::webview2)
        .withWinWebView2Options(
            juce::WebBrowserComponent::Options::WinWebView2 {}
                .withUserDataFolder(
                    juce::File::getSpecialLocation(juce::File::tempDirectory)
                        .getChildFile("APPMOStudioWebView2")));
#endif

    return opts;
}
#if defined(APPMO_HAS_EMBEDDED_WEB_DIST) && APPMO_HAS_EMBEDDED_WEB_DIST
std::optional<juce::WebBrowserComponent::Resource> serveEmbeddedResource(const juce::String& relPath)
{
    auto memStream = std::make_unique<juce::MemoryInputStream>(
        APPMOStudioWebAssets::web_dist_zip,
        static_cast<size_t>(APPMOStudioWebAssets::web_dist_zipSize),
        false);
    juce::ZipFile archive(memStream.get(), false);

    auto entryIndex = archive.getIndexOfFileName(relPath, true);
    if (entryIndex < 0)
        entryIndex = archive.getIndexOfFileName("./" + relPath, true);
    if (entryIndex < 0)
        return std::nullopt;

    std::unique_ptr<juce::InputStream> entryStream(archive.createStreamForEntry(entryIndex));
    if (entryStream == nullptr)
        return std::nullopt;

    juce::MemoryBlock bytes;
    entryStream->readIntoMemoryBlock(bytes);

    std::vector<std::byte> body(bytes.getSize());
    if (bytes.getSize() > 0)
        std::memcpy(body.data(), bytes.getData(), bytes.getSize());

    const auto dotIdx = relPath.lastIndexOfChar('.');
    const auto ext = dotIdx >= 0 ? relPath.substring(dotIdx) : juce::String {};
    return juce::WebBrowserComponent::Resource {
        std::move(body),
        mimeTypeForExtension(ext).toStdString(),
    };
}
#endif
} // namespace

APPMOStudioAudioProcessorEditor::APPMOStudioAudioProcessorEditor(APPMOStudioAudioProcessor& p)
    : AudioProcessorEditor(&p),
      processorRef(p),
      webDistDir(resolveWebDistDir()),
      webView(makeWebOptions(
          this,
          [this](const juce::String& url) { return serveStaticResource(url); },
          [this](const juce::var& payload) { handleStartMidiDrag(payload); },
          [this](const juce::var& payload) { handleExportToDisk(payload); },
          [this](const juce::var&) { pushDawSyncToWeb(processorRef.getTransportSnapshot()); }))
{
    setSize(1240, 820);
    setResizable(true, true);
    setResizeLimits(920, 640, 2560, 1600);

    addAndMakeVisible(webView);
    webView.goToURL(juce::WebBrowserComponent::getResourceProviderRoot());

    lastSnapshot = processorRef.getTransportSnapshot();
    startTimerHz(4);
}

APPMOStudioAudioProcessorEditor::~APPMOStudioAudioProcessorEditor()
{
    stopTimer();
}

void APPMOStudioAudioProcessorEditor::paint(juce::Graphics& g)
{
    g.fillAll(juce::Colour::fromRGB(13, 15, 18));
}

void APPMOStudioAudioProcessorEditor::resized()
{
    webView.setBounds(getLocalBounds());
}

void APPMOStudioAudioProcessorEditor::timerCallback()
{
    const auto snap = processorRef.getTransportSnapshot();
    const bool changed = std::abs(snap.bpm - lastSnapshot.bpm) > 0.01
                         || snap.numerator != lastSnapshot.numerator
                         || snap.denominator != lastSnapshot.denominator
                         || snap.isPlaying != lastSnapshot.isPlaying;
    if (changed)
    {
        lastSnapshot = snap;
        pushDawSyncToWeb(snap);
    }
}

void APPMOStudioAudioProcessorEditor::pushDawSyncToWeb(const DawTransportSnapshot& snap)
{
    auto* obj = new juce::DynamicObject();
    obj->setProperty("bpm", snap.bpm);
    obj->setProperty("numerator", snap.numerator);
    obj->setProperty("denominator", snap.denominator);
    obj->setProperty("isPlaying", snap.isPlaying);
    webView.emitEventIfBrowserIsVisible("dawSync", juce::var(obj));
}

std::optional<juce::File> APPMOStudioAudioProcessorEditor::downloadMidiToTemp(
    const juce::String& generationId,
    const juce::String& midiUrl)
{
    juce::String resolvedUrl = midiUrl;
    if (resolvedUrl.startsWithChar('/'))
    {
        const auto apiBase = juce::SystemStats::getEnvironmentVariable("APPMO_API_BASE", "http://127.0.0.1:8000");
        resolvedUrl = apiBase.trimCharactersAtEnd("/") + resolvedUrl;
    }

    juce::URL url(resolvedUrl);
    auto stream = url.createInputStream(juce::URL::InputStreamOptions(juce::URL::ParameterHandling::inAddress)
                                            .withConnectionTimeoutMs(4000));
    if (stream == nullptr)
        return std::nullopt;

    juce::MemoryBlock midiData;
    stream->readIntoMemoryBlock(midiData);
    if (midiData.isEmpty())
        return std::nullopt;

    auto tempDir = juce::File::getSpecialLocation(juce::File::tempDirectory)
                       .getChildFile("APPMOStudioExports");
    tempDir.createDirectory();

    auto safeId = generationId.isNotEmpty() ? generationId : "clip";
    auto tempFile = tempDir.getChildFile("appmo_" + safeId + ".mid");
    if (!tempFile.replaceWithData(midiData.getData(), midiData.getSize()))
        return std::nullopt;

    return tempFile;
}

void APPMOStudioAudioProcessorEditor::beginExternalMidiDrag(const juce::String& filePath)
{
    // Always pass `this` as a valid sourceComponent for DAW timeline DnD reliability.
    juce::DragAndDropContainer::performExternalDragDropOfFiles({ filePath }, false, this);
}

void APPMOStudioAudioProcessorEditor::handleStartMidiDrag(const juce::var& payload)
{
    const auto genId = payload.getProperty("generationId", "clip").toString();
    const auto midiUrl = payload.getProperty("midiUrl", "").toString();
    if (midiUrl.isEmpty())
        return;

    juce::Component::SafePointer<APPMOStudioAudioProcessorEditor> safeThis(this);
    juce::Thread::launch([safeThis, genId, midiUrl]() {
        if (safeThis == nullptr)
            return;
        const auto tempFile = safeThis->downloadMidiToTemp(genId, midiUrl);
        if (!tempFile.has_value())
            return;

        juce::MessageManager::callAsync([safeThis, filePath = tempFile->getFullPathName()]() {
            if (safeThis == nullptr)
                return;
            safeThis->beginExternalMidiDrag(filePath);
        });
    });
}

void APPMOStudioAudioProcessorEditor::handleExportToDisk(const juce::var& payload)
{
    const auto genId = payload.getProperty("generationId", "clip").toString();
    const auto midiUrl = payload.getProperty("midiUrl", "").toString();
    if (midiUrl.isEmpty())
        return;

    juce::Component::SafePointer<APPMOStudioAudioProcessorEditor> safeThis(this);
    juce::Thread::launch([safeThis, genId, midiUrl]() {
        if (safeThis == nullptr)
            return;
        const auto tempFile = safeThis->downloadMidiToTemp(genId, midiUrl);
        if (!tempFile.has_value())
            return;

        juce::MessageManager::callAsync([safeThis, genId, temp = *tempFile]() {
            if (safeThis == nullptr)
                return;
            safeThis->fileChooser = std::make_unique<juce::FileChooser>(
                "Save APPMO MIDI Clip",
                juce::File::getSpecialLocation(juce::File::userDesktopDirectory)
                    .getChildFile("appmo_" + genId + ".mid"),
                "*.mid");

            const auto flags = juce::FileBrowserComponent::saveMode
                               | juce::FileBrowserComponent::canSelectFiles;
            safeThis->fileChooser->launchAsync(flags, [temp](const juce::FileChooser& fc) {
                const auto dest = fc.getResult();
                if (dest != juce::File {})
                    temp.copyFileTo(dest);
            });
        });
    });
}

std::optional<juce::WebBrowserComponent::Resource>
APPMOStudioAudioProcessorEditor::serveStaticResource(const juce::String& url)
{
    juce::String relPath = url.upToFirstOccurrenceOf("?", false, false);
    if (relPath == "/" || relPath.isEmpty())
        relPath = "/index.html";
    if (relPath.startsWithChar('/'))
        relPath = relPath.substring(1);

    const bool hasEnvOverride =
        juce::SystemStats::getEnvironmentVariable("APPMO_WEB_DIST_DIR", "").isNotEmpty();

#if defined(APPMO_HAS_EMBEDDED_WEB_DIST) && APPMO_HAS_EMBEDDED_WEB_DIST
    if (!hasEnvOverride)
    {
        if (auto embedded = serveEmbeddedResource(relPath))
            return embedded;
    }
#else
    juce::ignoreUnused(hasEnvOverride);
#endif

    const auto targetFile = webDistDir.getChildFile(relPath);
    if (!targetFile.existsAsFile())
        return std::nullopt;

    juce::MemoryBlock bytes;
    if (!targetFile.loadFileAsData(bytes))
        return std::nullopt;

    std::vector<std::byte> body(bytes.getSize());
    if (bytes.getSize() > 0)
        std::memcpy(body.data(), bytes.getData(), bytes.getSize());
    return juce::WebBrowserComponent::Resource {
        std::move(body),
        mimeTypeForExtension(targetFile.getFileExtension()).toStdString(),
    };
}
