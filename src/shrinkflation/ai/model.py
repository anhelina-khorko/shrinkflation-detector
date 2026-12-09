import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

from .prompt import SYSTEM_PROMPT
from .rules import LABELS

MODEL_NAME = "Qwen/Qwen2.5-1.5B-Instruct"
LETTERS = ["A", "B", "C", "D"]


class ChangeClassifier:
    def __init__(self, model_name=MODEL_NAME, threads=None):
        if threads:
            torch.set_num_threads(threads)
        self.model_name = model_name
        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        self.tokenizer.padding_side = "left"
        self.model = AutoModelForCausalLM.from_pretrained(model_name, dtype=torch.float32).eval()
        self.letter_ids = [self.tokenizer.encode(" " + letter, add_special_tokens=False)[0] for letter in LETTERS]

    def _prompt(self, text):
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": text}]
        prompt = self.tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        return prompt + "Answer:"

    @torch.inference_mode()
    def predict(self, texts):
        encoded = self.tokenizer([self._prompt(t) for t in texts], return_tensors="pt", padding=True)
        logits = self.model(**encoded).logits[:, -1, :]
        probs = torch.softmax(logits[:, self.letter_ids].float(), dim=-1)
        best = probs.argmax(dim=-1)
        return [(LABELS[int(i)], float(probs[n, i])) for n, i in enumerate(best)]
