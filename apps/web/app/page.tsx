import { Recorder } from "@/components/Recorder";

export default function Home() {
  return (
    <main>
      <h1>KeralaAgent</h1>
      <p>ബട്ടൺ അമർത്തി മലയാളത്തിൽ സംസാരിക്കൂ</p>
      <p lang="en" className="hint">Press the button and speak in Malayalam</p>
      <Recorder />
      <p lang="en" className="hint">
        Your voice and questions are sent to Google, which may use them to improve its products and
        have people review them, so do not say anything private. Answers are looked up
        online but can still be wrong, so check anything important at its source.
      </p>
    </main>
  );
}
