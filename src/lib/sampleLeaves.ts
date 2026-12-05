import type { CropId, LocalizedText } from "@/services/types";

/**
 * Sample leaves for people who are just looking around. They were picked to show how Ankur behaves
 * (a clear result, a withheld result, an honest "not sure"), NOT to measure how accurate it is, and
 * the page says so. What each one does was checked by running the real model on the shipped file;
 * if the models change, re-check `expect` (the backend test for demo photos does not cover it).
 * Credits and licences: public/photos/credits.json.
 */
export interface SampleLeaf {
  id: string;
  file: string;
  crop: CropId;
  name: LocalizedText;
  /** What Ankur is expected to do with this photo, in plain words. */
  expect: LocalizedText;
}

export const SAMPLE_LEAVES: readonly SampleLeaf[] = [
  {
    id: "tomato-late-blight",
    file: "/photos/samples/tomato-late-blight-1.webp",
    crop: "tomato",
    name: { en: "Tomato leaf with late blight", bn: "টমেটো পাতায় নাবি ধসা" },
    expect: {
      en: "A clear case: the model is confident, so you get a result and can see where it looked.",
      bn: "পরিষ্কার উদাহরণ: মডেল নিশ্চিত, তাই ফলাফল পাবেন এবং দেখতে পারবেন মডেল কোথায় তাকিয়েছে।",
    },
  },
  {
    id: "potato-late-blight",
    file: "/photos/samples/potato-late-blight-1.webp",
    crop: "potato",
    name: { en: "Potato leaf with late blight", bn: "আলু পাতায় নাবি ধসা" },
    expect: {
      en: "The model reads it as tomato late blight (the same disease on another crop), so Ankur warns that it looks like a different crop and asks you to check.",
      bn: "মডেল এটিকে টমেটোর নাবি ধসা পড়ে (অন্য ফসলে একই রোগ), তাই অঙ্কুর জানায় ছবিটি অন্য ফসলের মতো দেখাচ্ছে এবং যাচাই করতে বলে।",
    },
  },
  {
    id: "maize-leaf-blight",
    file: "/photos/samples/maize-leaf-blight-1.webp",
    crop: "maize",
    name: { en: "Maize in the field, leaf blight", bn: "মাঠের ভুট্টা, পাতা ধসা" },
    expect: {
      en: "A busy field photo: the model is not sure, so Ankur says \"no confident match\" instead of guessing.",
      bn: "মাঠের জটিল ছবি: মডেল নিশ্চিত নয়, তাই অনুমান না করে অঙ্কুর বলে \"নিশ্চিত কোনো মিল পাওয়া যায়নি\"।",
    },
  },
  {
    id: "rice-leaf",
    file: "/photos/leaf.webp",
    crop: "rice",
    name: { en: "Rice leaves with dew", bn: "শিশিরে ভেজা ধানের পাতা" },
    expect: {
      en: "The rice model is cautious and recognises only two diseases, so this also ends in \"no confident match\".",
      bn: "ধানের মডেল সতর্ক এবং মাত্র দুটি রোগ চেনে, তাই এখানেও \"নিশ্চিত কোনো মিল পাওয়া যায়নি\" দেখায়।",
    },
  },
];
