#include "PluginProcessor.h"
#include "PluginEditor.h"

APPMOStudioAudioProcessor::APPMOStudioAudioProcessor()
    : AudioProcessor(BusesProperties()
                         .withInput("Input", juce::AudioChannelSet::stereo(), true)
                         .withOutput("Output", juce::AudioChannelSet::stereo(), true))
{
}

void APPMOStudioAudioProcessor::prepareToPlay(double, int) {}

void APPMOStudioAudioProcessor::releaseResources() {}

bool APPMOStudioAudioProcessor::isBusesLayoutSupported(const BusesLayout& layouts) const
{
    const auto& out = layouts.getMainOutputChannelSet();
    if (out != juce::AudioChannelSet::mono() && out != juce::AudioChannelSet::stereo())
        return false;
    return true;
}

void APPMOStudioAudioProcessor::processBlock(juce::AudioBuffer<float>& buffer,
                                             juce::MidiBuffer&)
{
    juce::ScopedNoDenormals noDenormals;

    // Pass audio through untouched while polling DAW transport metadata lock-free.
    for (auto i = getTotalNumInputChannels(); i < getTotalNumOutputChannels(); ++i)
        buffer.clear(i, 0, buffer.getNumSamples());

    if (auto* playHead = getPlayHead())
    {
        if (const auto pos = playHead->getPosition())
        {
            if (const auto bpm = pos->getBpm())
                dawBpm.store(*bpm, std::memory_order_relaxed);

            if (const auto sig = pos->getTimeSignature())
            {
                dawNumerator.store(sig->numerator, std::memory_order_relaxed);
                dawDenominator.store(sig->denominator, std::memory_order_relaxed);
            }

            dawIsPlaying.store(pos->getIsPlaying(), std::memory_order_relaxed);
        }
    }
}

DawTransportSnapshot APPMOStudioAudioProcessor::getTransportSnapshot() const noexcept
{
    return DawTransportSnapshot {
        dawBpm.load(std::memory_order_relaxed),
        dawNumerator.load(std::memory_order_relaxed),
        dawDenominator.load(std::memory_order_relaxed),
        dawIsPlaying.load(std::memory_order_relaxed),
    };
}

juce::AudioProcessorEditor* APPMOStudioAudioProcessor::createEditor()
{
    return new APPMOStudioAudioProcessorEditor(*this);
}

void APPMOStudioAudioProcessor::getStateInformation(juce::MemoryBlock& destData)
{
    juce::ValueTree state("APPMOStudioState");
    state.setProperty("bpm", dawBpm.load(std::memory_order_relaxed), nullptr);
    state.setProperty("numerator", dawNumerator.load(std::memory_order_relaxed), nullptr);
    state.setProperty("denominator", dawDenominator.load(std::memory_order_relaxed), nullptr);
    if (auto xml = state.createXml())
        copyXmlToBinary(*xml, destData);
}

void APPMOStudioAudioProcessor::setStateInformation(const void* data, int sizeInBytes)
{
    if (auto xml = getXmlFromBinary(data, sizeInBytes))
    {
        const auto state = juce::ValueTree::fromXml(*xml);
        if (state.isValid())
        {
            dawBpm.store(static_cast<double>(state.getProperty("bpm", 108.0)),
                         std::memory_order_relaxed);
            dawNumerator.store(static_cast<int>(state.getProperty("numerator", 7)),
                               std::memory_order_relaxed);
            dawDenominator.store(static_cast<int>(state.getProperty("denominator", 8)),
                                 std::memory_order_relaxed);
        }
    }
}

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter()
{
    return new APPMOStudioAudioProcessor();
}
