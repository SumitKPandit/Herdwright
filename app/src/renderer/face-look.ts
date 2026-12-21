// T505: what a teammate's face is, without the DOM. Her own picture wins; else her number draws a friendly face (eyes, a
// mouth and one extra, each one of four, so 64 faces: the user picked this look from the mock-ups, 2026-12-21); else it is
// the letter on her colour, as every teammate had before. `face.ts` draws what this says.

/** A teammate as a face needs her: `face` is her number and `face_image` her own picture as a data URL (both may be absent). */
export type FaceOf = { name: string; colour: string | null | undefined; face?: number | null; face_image?: string | null };
export type Look =
  | { kind: "letter"; letter: string; colour: string | null }
  | { kind: "picture"; url: string }
  | { kind: "drawing"; colour: string | null; eyes: number; mouth: number; extra: number };

const KINDS = 4; // of eyes, of mouths and of extras

export function faceLook(who: FaceOf): Look {
  const colour = who.colour ?? null;
  if (who.face_image) return { kind: "picture", url: who.face_image };
  if (who.face === null || who.face === undefined) return { kind: "letter", letter: who.name.slice(0, 1).toUpperCase(), colour };
  // shortcut: 64 looks, so numbers repeat after 64; a bijection on 0-63 whose six consecutive numbers all differ
  const eyes = who.face % KINDS;
  const mouth = (Math.floor(who.face / KINDS) + eyes) % KINDS;
  const extra = Math.floor(who.face / KINDS ** 2) % KINDS;
  return { kind: "drawing", colour, eyes, mouth, extra };
}
