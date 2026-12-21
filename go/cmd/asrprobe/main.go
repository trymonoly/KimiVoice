package main

import (
	"encoding/binary"
	"fmt"
	"log"
	"math"
	"os"
	"path/filepath"

	sherpa "github.com/k2-fsa/sherpa-onnx-go/v2/sherpa_onnx"
)

func readWav(path string) ([]float32, int, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, 0, err
	}
	if len(data) < 12 || string(data[0:4]) != "RIFF" || string(data[8:12]) != "WAVE" {
		return nil, 0, fmt.Errorf("not a RIFF/WAVE file")
	}
	var channels, rate, bits int
	var pcm []byte
	for pos := 12; pos+8 <= len(data); {
		id := string(data[pos : pos+4])
		size := int(binary.LittleEndian.Uint32(data[pos+4 : pos+8]))
		body := pos + 8
		if body+size > len(data) {
			break
		}
		switch id {
		case "fmt ":
			if size >= 16 {
				format := int(binary.LittleEndian.Uint16(data[body : body+2]))
				channels = int(binary.LittleEndian.Uint16(data[body+2 : body+4]))
				rate = int(binary.LittleEndian.Uint32(data[body+4 : body+8]))
				bits = int(binary.LittleEndian.Uint16(data[body+14 : body+16]))
				if format != 1 {
					return nil, 0, fmt.Errorf("only PCM WAV is supported, got format %d", format)
				}
			}
		case "data":
			pcm = data[body : body+size]
		}
		pos = body + size
		if size%2 == 1 {
			pos++
		}
	}
	if len(pcm) == 0 || channels == 0 || rate == 0 || bits != 16 {
		return nil, 0, fmt.Errorf("unsupported WAV: channels=%d rate=%d bits=%d", channels, rate, bits)
	}
	count := len(pcm) / 2
	samples := make([]float32, count/channels)
	for i := 0; i < len(samples); i++ {
		var sum float32
		for c := 0; c < channels; c++ {
			offset := (i*channels + c) * 2
			value := int16(binary.LittleEndian.Uint16(pcm[offset : offset+2]))
			sum += float32(value) / 32768.0
		}
		samples[i] = sum / float32(channels)
	}
	if rate != 16000 {
		duration := float64(len(samples)) / float64(rate)
		target := int(math.Round(duration * 16000))
		resampled := make([]float32, target)
		for i := range resampled {
			source := float64(i) * float64(rate) / 16000.0
			left := int(source)
			right := left + 1
			if right >= len(samples) {
				right = len(samples) - 1
			}
			frac := float32(source - float64(left))
			resampled[i] = samples[left]*(1-frac) + samples[right]*frac
		}
		samples = resampled
	}
	return samples, 16000, nil
}

func main() {
	wav := "D:/Kimi-Voice/runtime/go_asr_test.wav"
	if len(os.Args) > 1 {
		wav = os.Args[1]
	}
	samples, rate, err := readWav(wav)
	if err != nil {
		log.Fatal(err)
	}
	modelDir := "D:/Kimi-Voice/models/sense-voice"
	config := sherpa.OfflineRecognizerConfig{}
	config.ModelConfig.SenseVoice.Model = filepath.Join(modelDir, "model.int8.onnx")
	config.ModelConfig.SenseVoice.Language = "auto"
	config.ModelConfig.SenseVoice.UseInverseTextNormalization = 1
	config.ModelConfig.Tokens = filepath.Join(modelDir, "tokens.txt")
	config.ModelConfig.NumThreads = 4
	config.ModelConfig.Provider = "cpu"

	recognizer := sherpa.NewOfflineRecognizer(&config)
	if recognizer == nil {
		log.Fatal("failed to create recognizer")
	}
	defer sherpa.DeleteOfflineRecognizer(recognizer)

	stream := sherpa.NewOfflineStream(recognizer)
	defer sherpa.DeleteOfflineStream(stream)
	stream.AcceptWaveform(rate, samples)
	recognizer.Decode(stream)
	fmt.Println(stream.GetResult().Text)
}
