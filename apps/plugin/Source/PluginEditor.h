#pragma once

#include "PluginProcessor.h"
#include <juce_gui_extra/juce_gui_extra.h>
#include <optional>

class APPMOStudioAudioProcessorEditor final : public juce::AudioProcessorEditor,
                                              public juce::DragAndDropContainer,
                                              private juce::Timer
{
public:
    explicit APPMOStudioAudioProcessorEditor(APPMOStudioAudioProcessor&);
    ~APPMOStudioAudioProcessorEditor() override;

    void paint(juce::Graphics&) override;
    void resized() override;

private:
    void timerCallback() override;
    void pushDawSyncToWeb(const DawTransportSnapshot& snap);
    void handleStartMidiDrag(const juce::var& payload);
    void beginExternalMidiDrag(const juce::String& filePath);
    void handleExportToDisk(const juce::var& payload);
    std::optional<juce::File> downloadMidiToTemp(const juce::String& generationId,
                                                 const juce::String& midiUrl);
    std::optional<juce::WebBrowserComponent::Resource> serveStaticResource(
        const juce::String& url);

    APPMOStudioAudioProcessor& processorRef;
    juce::File webDistDir;
    DawTransportSnapshot lastSnapshot;
    std::unique_ptr<juce::FileChooser> fileChooser;
    juce::WebBrowserComponent webView;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR(APPMOStudioAudioProcessorEditor)
};
