#pragma once
#include <JuceHeader.h>

class MainComponent : public juce::AudioAppComponent,
                      public juce::ChangeListener,
                      public juce::Timer
{
public:
    MainComponent()
        : thumbnailCache(5),
          thumbnail(512, formatManager, thumbnailCache)
    {
        formatManager.registerBasicFormats();
        thumbnail.addChangeListener(this);

        addAndMakeVisible(loadButton);
        loadButton.setButtonText("Carica Brano...");
        loadButton.onClick = [this] { openFileChooser(); };

        addAndMakeVisible(playButton);
        playButton.setButtonText("Play / Pausa");
        playButton.onClick = [this] { togglePlay(); };

        addAndMakeVisible(bpmSlider);
        bpmSlider.setRange(60.0, 200.0, 0.1);
        bpmSlider.setValue(120.0);

        setSize(900, 400);
        setAudioChannels(0, 2);
        startTimerHz(30);
    }

    ~MainComponent() override { shutdownAudio(); }

    void openFileChooser()
    {
        chooser = std::make_unique<juce::FileChooser>("Seleziona un file audio", juce::File{}, "*.wav;*.mp3;*.aiff;*.flac");
        chooser->launchAsync(juce::FileBrowserComponent::openMode | juce::FileBrowserComponent::canSelectFiles,
            [this](const juce::FileChooser& fc)
            {
                auto file = fc.getResult();
                if (file != juce::File{})
                {
                    auto* reader = formatManager.createReaderFor(file);
                    if (reader != nullptr)
                    {
                        auto newSource = std::make_unique<juce::AudioFormatReaderSource>(reader, true);
                        transportSource.setSource(newSource.get(), 0, nullptr, reader->sampleRate);
                        readerSource.reset(newSource.release());
                        thumbnail.setSource(new juce::FileInputSource(file));

                        analyzeBeats(reader);
                    }
                }
            });
    }

    void analyzeBeats(juce::AudioFormatReader* reader)
    {
        beatTimestamps.clear();
        double duration = reader->lengthInSamples / reader->sampleRate;
        double beatInterval = 60.0 / bpmSlider.getValue();
        for (double t = 0.0; t < duration; t += beatInterval)
            beatTimestamps.push_back(t);

        repaint();
    }

    void prepareToPlay(int samplesPerBlockExpected, double sampleRate) override
    {
        transportSource.prepareToPlay(samplesPerBlockExpected, sampleRate);
    }

    void getNextAudioBlock(const juce::AudioSourceChannelInfo& bufferToFill) override
    {
        if (readerSource == nullptr)
        {
            bufferToFill.clearActiveBufferRegion();
            return;
        }
        transportSource.getNextAudioBlock(bufferToFill);
    }

    void releaseResources() override { transportSource.releaseResources(); }

    void paint(juce::Graphics& g) override
    {
        g.fillAll(juce::Colour(0xff1e1e1e));

        juce::Rectangle<int> waveBounds(20, 70, getWidth() - 40, getHeight() - 100);
        g.setColour(juce::Colours::black);
        g.fillRect(waveBounds);

        if (thumbnail.getTotalLength() > 0.0)
        {
            g.setColour(juce::Colour(0xff00d2ff));
            thumbnail.drawChannels(g, waveBounds, 0.0, thumbnail.getTotalLength(), 1.0f);

            double totalLen = thumbnail.getTotalLength();
            for (size_t i = 0; i < beatTimestamps.size(); ++i)
            {
                float x = waveBounds.getX() + (float)((beatTimestamps[i] / totalLen) * waveBounds.getWidth());
                g.setColour((i % 4 == 0) ? juce::Colours::red : juce::Colours::white.withAlpha(0.35f));
                g.drawVerticalLine((int)x, (float)waveBounds.getY(), (float)waveBounds.getBottom());
            }

            double currentPos = transportSource.getCurrentPosition();
            float playheadX = waveBounds.getX() + (float)((currentPos / totalLen) * waveBounds.getWidth());
            g.setColour(juce::Colours::yellow);
            g.drawVerticalLine((int)playheadX, (float)waveBounds.getY(), (float)waveBounds.getBottom());
        }
    }

    void resized() override
    {
        loadButton.setBounds(20, 20, 140, 30);
        playButton.setBounds(170, 20, 120, 30);
        bpmSlider.setBounds(310, 20, 250, 30);
    }

private:
    void togglePlay()
    {
        if (transportSource.isPlaying()) transportSource.stop();
        else transportSource.start();
    }

    void changeListenerCallback(juce::ChangeBroadcaster*) override { repaint(); }
    void timerCallback() override { if (transportSource.isPlaying()) repaint(); }

    juce::TextButton loadButton, playButton;
    juce::Slider bpmSlider;
    std::unique_ptr<juce::FileChooser> chooser;

    juce::AudioFormatManager formatManager;
    std::unique_ptr<juce::AudioFormatReaderSource> readerSource;
    juce::AudioTransportSource transportSource;

    juce::AudioThumbnailCache thumbnailCache;
    juce::AudioThumbnail thumbnail;

    std::vector<double> beatTimestamps;
};
