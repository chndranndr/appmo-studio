#pragma once

#include <atomic>
#include <juce_audio_processors/juce_audio_processors.h>

struct DawTransportSnapshot
{
    double bpm = 108.0;
    int numerator = 7;
    int denominator = 8;
    bool isPlaying = false;
};

class APPMOStudioAudioProcessor final : public juce::AudioProcessor
{
public:
    APPMOStudioAudioProcessor();
    ~APPMOStudioAudioProcessor() override = default;

    void prepareToPlay(double sampleRate, int samplesPerBlock) override;
    void releaseResources() override;
    bool isBusesLayoutSupported(const BusesLayout& layouts) const override;
    void processBlock(juce::AudioBuffer<float>&, juce::MidiBuffer&) override;

    juce::AudioProcessorEditor* createEditor() override;
    bool hasEditor() const override { return true; }

    const juce::String getName() const override { return "APPMO Studio"; }
    bool acceptsMidi() const override { return true; }
    bool producesMidi() const override { return true; }
    bool isMidiEffect() const override { return false; }
    double getTailLengthSeconds() const override { return 0.0; }

    int getNumPrograms() override { return 1; }
    int getCurrentProgram() override { return 0; }
    void setCurrentProgram(int) override {}
    const juce::String getProgramName(int) override { return {}; }
    void changeProgramName(int, const juce::String&) override {}

    void getStateInformation(juce::MemoryBlock& destData) override;
    void setStateInformation(const void* data, int sizeInBytes) override;

    DawTransportSnapshot getTransportSnapshot() const noexcept;

private:
    std::atomic<double> dawBpm { 108.0 };
    std::atomic<int> dawNumerator { 7 };
    std::atomic<int> dawDenominator { 8 };
    std::atomic<bool> dawIsPlaying { false };

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR(APPMOStudioAudioProcessor)
};
