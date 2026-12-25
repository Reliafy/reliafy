import { useEffect, useRef, useState } from "react";

const PAUSE = 300; // ms with nothing typed before the address says it

// A search box whose words are in the page's address, so a link or a saved view holds them. What's typed shows at
// once and goes to the address once the typing stops; an address changed some other way (a view chosen, Back) is
// put in the box. `asked`: the words in the address. Returns [words, setWords].
export default function useAddressWords(asked, onAsk) {
  const [words, setWords] = useState(asked);
  const sent = useRef(asked); // what this box last put in the address
  const ask = useRef(onAsk);
  ask.current = onAsk;
  useEffect(() => {
    if (asked === sent.current) return;
    sent.current = asked;
    setWords(asked);
  }, [asked]);
  useEffect(() => {
    if (words === sent.current) return undefined;
    const wait = setTimeout(() => {
      sent.current = words;
      ask.current(words);
    }, PAUSE);
    return () => clearTimeout(wait);
  }, [words]);
  return [words, setWords];
}
