import { useNavigate } from "react-router";
import { toast } from "sonner";
import { VoiceBrowser } from "@/components/VoiceBrowser";
import { Page } from "@/components/ui";
import { useVoices } from "@/lib/queries";
import { useStore } from "@/lib/store";
import { describeVoice } from "@/lib/text";

export function Voices() {
  const { options, setOptions } = useStore();
  const { data: voices } = useVoices();
  const navigate = useNavigate();
  return (
    <Page title="Voices" intro="Press play to hear a voice. Click its name to use it.">
      <VoiceBrowser
        value={options.voice}
        onSelect={(voice) => {
          setOptions({ voice });
          toast.success(`${describeVoice(voice, voices).name} is now your voice`, {
            action: { label: "Open Studio", onClick: () => navigate("/") },
          });
        }}
      />
    </Page>
  );
}
