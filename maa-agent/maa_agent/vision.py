"""MaaFramework screenshot/OCR/template matching. Never uses desktop automation."""
from datetime import datetime, timezone
from pathlib import Path
import json
import shutil
import re
import time
from uuid import uuid4
from .config import RUNTIME, write_json
from .state import classify_stage_mode, interpret, parse_battle_hud


def wait(job, seconds=30):
    deadline = time.monotonic() + seconds
    while not job.done:
        if time.monotonic() >= deadline:
            raise TimeoutError('Framework operation timed out; do not blindly repeat inputs')
        time.sleep(.05)
    if not job.succeeded:
        raise RuntimeError('Framework operation failed')
    return job


_STAGE_PREFIX = r'(?:[A-Z]+\d*|\d+)(?:-[A-Z]+)*'
_STAGE_CODE_RE = re.compile(rf'{_STAGE_PREFIX}-\d+')
_STAGE_OCR_RE = re.compile(rf'({_STAGE_PREFIX})-([\d|Il]+)')
_STAGE_PREFIX_RE = re.compile(rf'({_STAGE_PREFIX})-[^\s-]+')


def is_stage_code(text):
    """Recognize normal and nested event codes such as HE-6 / HE-EX-7."""
    return bool(_STAGE_CODE_RE.fullmatch(str(text)))


def normalize_stage_code(text):
    text = str(text).translate(str.maketrans({'—':'-', '–':'-'}))
    match = _STAGE_OCR_RE.fullmatch(text)
    if not match:
        return None
    suffix = match.group(2).translate(str.maketrans({'|':'1', 'I':'1', 'l':'1'}))
    if not suffix.isdigit():
        return None
    return f'{match.group(1)}-{suffix}'


def stage_header_evidence(words, metadata):
    """Infer codes only from header evidence; keep original OCR untouched."""
    header = [w for w in words if w.get('score', 0) >= .75
              and w['box'][0] >= 750 and 65 <= w['box'][1] <= 145]
    evidence = []
    direct_codes = set()
    prefixes = set()
    for word in header:
        text = word['text'].translate(str.maketrans({'—':'-', '–':'-'}))
        prefix = _STAGE_PREFIX_RE.fullmatch(text)
        if prefix:
            prefixes.add(prefix.group(1))
        code = normalize_stage_code(text) if word['score'] >= .8 else None
        if code:
            direct_codes.add(code)
            evidence.append({**word, 'text':code, 'source_text':word['text'], 'source':'stage_header_ocr'})
    titles = [w for w in header if w['score'] >= .8]
    candidates = {(m.get('code'), m.get('name')) for m in metadata
                  if isinstance(m.get('code'), str) and m['code'].rpartition('-')[0] in prefixes
                  and any(w['text'] == m.get('name') for w in titles)}
    codes = {code for code, _ in candidates}
    if len(direct_codes) > 1 or len(codes) > 1 or (codes and direct_codes and codes != direct_codes):
        return []
    if len(candidates) == 1:
        code, title = next(iter(candidates))
        word = next(w for w in titles if w['text'] == title)
        evidence.append({**word, 'text':code, 'source_text':word['text'], 'source':'stage_title_metadata'})
    return evidence


class Vision:
    def __init__(self, settings):
        from maa.controller import AdbController
        from maa.resource import Resource
        from maa.tasker import Tasker
        from maa.toolkit import Toolkit
        from maa.define import LoggingLevelEnum
        Tasker.set_stdout_level(LoggingLevelEnum.Off)
        self.settings = settings
        bundle = RUNTIME / 'vision'
        model = bundle / 'model/ocr'
        model.mkdir(parents=True, exist_ok=True)
        for src, name in [('det/inference.onnx','det.onnx'), ('rec/inference.onnx','rec.onnx'), ('rec/keys.txt','keys.txt')]:
            source = settings.data / 'resource/PaddleOCR' / src
            target = model / name
            if not target.exists() or target.stat().st_mtime < source.stat().st_mtime:
                shutil.copy2(source, target)
        (bundle / 'image').mkdir(exist_ok=True)
        self.templates = {}
        for name, source in {'menu':'QuickSwitch/Menu.png', 'home_entry':'QuickSwitch/Home.png',
                             'battle':'Battle/BattleFlag/BattleOfficiallyBegin.png',
                             'stars_3':'Battle/StageDrops/StageDrops-Stars-3.png',
                             'stars_2':'Battle/StageDrops/StageDrops-Stars-2.png'}.items():
            original = settings.data / 'resource/template' / source
            if original.is_file():
                shutil.copy2(original, bundle / 'image' / f'{name}.png')
                self.templates[name] = f'{name}.png'
        if not (bundle / 'pipeline/observe.json').exists():
            write_json(bundle / 'pipeline/observe.json', {'Observe': {'recognition':'DirectHit','action':'DoNothing'}})
        Toolkit.init_option(str(RUNTIME / 'framework'))
        self.controller = AdbController(settings.adb, settings.device)
        wait(self.controller.post_connection())
        self.resource = Resource()
        wait(self.resource.post_bundle(bundle))
        self.tasker = Tasker()
        self.tasker.bind(self.resource, self.controller)
        if not self.tasker.inited:
            raise RuntimeError('Framework tasker not initialized')

    def recognize(self, kind, params, image):
        task = wait(self.tasker.post_recognition(kind, params, image)).get()
        node = self.tasker.get_node_detail(task.node_id_list[-1])
        return node.recognition

    def match(self, name, image):
        from maa.pipeline import JTemplateMatch
        if name not in self.templates:
            return None
        regions = {'menu':(190,0,160,140), 'home_entry':(0,180,180,190), 'battle':(1100,0,180,100),
                   'stars_3':(50,270,250,100), 'stars_2':(50,270,250,100)}
        result = self.recognize('TemplateMatch', JTemplateMatch(template=[self.templates[name]], threshold=[.9], roi=regions[name]), image)
        return result.raw_detail.get('best') if result.hit else None

    def observe(self):
        from maa.pipeline import JOCR
        from PIL import Image
        image = wait(self.controller.post_screencap()).get()
        if image is None or image.shape[:2] != (720,1280):
            raise ValueError('Expected normalized 1280x720 capture; refusing coordinate assumptions')
        ocr = self.recognize('OCR', JOCR(roi=(0,0,1280,720), threshold=.75), image)
        words = ocr.raw_detail.get('all', [])
        matches = {name:self.match(name,image) for name in self.templates}
        result = interpret(words, {key:bool(value) for key,value in matches.items()})
        if result['state'] == 'stage_ready':
            header = self.recognize('OCR',JOCR(roi=(750,65,500,100),threshold=.8),image)
            if not hasattr(self, '_stage_metadata'):
                overview = {}
                for root in (self.settings.data / 'resource', self.settings.data / 'MaaResource/resource'):
                    try:
                        overview.update(json.loads((root / 'Arknights-Tile-Pos/overview.json').read_text(encoding='utf-8')))
                    except (OSError, ValueError):
                        pass  # OCR remains available when optional map metadata is absent.
                self._stage_metadata = list(overview.values())
            words.extend(stage_header_evidence(words + header.raw_detail.get('all', []), self._stage_metadata))
            result = interpret(words,{key:bool(value) for key,value in matches.items()})
        if result['state'] == 'navigable_page':
            # Hard-stage red/black badges can disappear in full-screen OCR.
            # A second pass isolates their white text, retaining only full H codes.
            import numpy as np
            white = (image.min(axis=2) > 160) & ((image.max(axis=2).astype(int)-image.min(axis=2)) < 65)
            filtered = np.repeat((white*255).astype('uint8')[:,:,None],3,axis=2)
            extra = self.recognize('OCR',JOCR(roi=(0,100,1280,450),threshold=.85),filtered)
            words.extend(w for w in extra.raw_detail.get('all',[]) if w.get('score',0) >= .85 and re.fullmatch(r'H\d+-\d+',w.get('text','')))
            result = interpret(words,{key:bool(value) for key,value in matches.items()})
        result['matches'] = matches
        result['words'] = words
        result['observed_at'] = datetime.now(timezone.utc).isoformat()
        folder = RUNTIME / 'observations'
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f'{uuid4().hex}.png'
        Image.fromarray(image[:,:,::-1]).save(path)
        result['screenshot'] = str(path)
        write_json(path.with_suffix('.json'), result)
        return result

    def battle_hud(self, save_to=None):
        """Fast, read-only HUD read used by the in-battle leak watcher.

        This deliberately avoids full-screen OCR, template matches and a PNG
        write on every poll. A screenshot and OCR words are saved only when the
        watcher asks for evidence (on a suspected/confirmed leak).
        """
        from maa.pipeline import JOCR
        from PIL import Image
        image = wait(self.controller.post_screencap()).get()
        if image is None or image.shape[:2] != (720, 1280):
            raise ValueError('Expected normalized 1280x720 capture; refusing coordinate assumptions')
        ocr = self.recognize('OCR', JOCR(roi=(450, 0, 370, 100), threshold=.72), image)
        words = ocr.raw_detail.get('all', [])
        hud = parse_battle_hud(words)
        # The life counter is tiny and turns red at low remaining life (and in
        # challenge mode).  In that state the full-HUD OCR can omit it or read
        # a red "1" as "7" (sometimes with a high score), which made the leak
        # guard either blind or use a bogus baseline.  Re-read that one digit
        # from an upscaled crop for every poll instead.
        from PIL import Image as PILImage
        import numpy as np
        rgb = PILImage.fromarray(image[:, :, ::-1])
        life_crop = rgb.crop((735, 5, 790, 55))
        life_crop = life_crop.resize(
            (life_crop.width * 3, life_crop.height * 3),
            PILImage.Resampling.LANCZOS,
        )
        life_ocr = self.recognize(
            'OCR', JOCR(threshold=.2), np.array(life_crop)[:, :, ::-1],
        )
        life_candidates = []
        for word in life_ocr.raw_detail.get('all', []):
            text = str(word.get('text') or '').strip().replace('O', '0')
            text = text.translate(str.maketrans({'I': '1', 'l': '1', '|': '1'}))
            score = float(word.get('score') or 0)
            if re.fullmatch(r'\d{1,2}', text) and score >= .8:
                life_candidates.append((score, int(text)))
        if life_candidates:
            confidence, life = max(life_candidates, key=lambda item: item[0])
            hud.update(remaining_life=life, life_confidence=confidence)
        else:
            # Do not fall back to the unreliable full-HUD red-digit reading.
            hud.update(remaining_life=None, life_confidence=None)
        hud['observed_at'] = datetime.now(timezone.utc).isoformat()
        if save_to:
            out = Path(save_to)
            out.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(image[:, :, ::-1]).save(out)
            write_json(out.with_suffix('.json'), {
                **hud,
                'screenshot': str(out),
                'words': words,
            })
            hud['screenshot'] = str(out)
        return hud

    def click_match(self, match):
        if not match or 'box' not in match:
            raise ValueError('No matched target')
        x,y,w,h = match['box']
        wait(self.controller.post_click(x+w//2,y+h//2))

    def _ensure_stage_mode(self, observation, code, mode):
        """Require the declared mode, switching only via an observed mode button."""
        controls = classify_stage_mode(observation.get('words', []))
        if controls['mode'] == mode:
            return {**observation, 'stage_verified': True, 'mode_verified': True,
                    'mode_controls': controls}
        switch_label = {'normal': '普通难度', 'raid': '突袭模式'}.get(mode)
        if (controls['mode'] not in ('normal', 'raid') or controls['switch_label'] != switch_label
                or controls['switch_box'] is None):
            raise ValueError(
                f'mode_not_verified: expected {mode} but observed {controls["mode"]} '
                f'(start={controls["start_label"]}, switch={controls["switch_label"]})'
            )
        x, y, width, height = controls['switch_box']
        point = (int(x + width // 2), int(y + height // 2))
        wait(self.controller.post_click(*point))
        for _ in range(4):
            time.sleep(1)
            current = self.observe()
            updated = classify_stage_mode(current.get('words', []))
            if (current.get('state') == 'stage_ready' and updated['mode'] == mode
                    and any(re.search(re.escape(code) + r'(?!\d)', text) for text in current.get('stage_text', []))):
                return {**current, 'stage_verified': True, 'mode_verified': True,
                        'mode_controls': updated,
                        'mode_switch': {'from': controls['mode'], 'to': mode, 'clicked': list(point)}}
        raise ValueError(f'mode_switch_not_verified: expected {mode} after selecting {switch_label}')

    def open_stage(self, code, mode=None):
        """Open a stage within the current chapter; never press Start Operation.

        With ``mode`` equal to normal/raid, also verify the selected bottom-bar
        mode and switch it only when the corresponding OCR control is visible.
        Hard/adverse mode is not auto-selected or auto-retried by this path.
        """
        if not is_stage_code(code):
            raise ValueError('Invalid stage code')
        if mode == 'hard':
            raise ValueError('hard_mode_navigation_unsupported: select the hard environment manually')
        if mode not in (None, 'normal', 'raid'):
            raise ValueError('Invalid stage mode')
        direction = -1
        previous_codes = None
        repeated = 0
        for attempt in range(18):
            observation = self.observe()
            if observation['state'] == 'stage_ready':
                if any(re.search(re.escape(code) + r'(?!\d)', text) for text in observation['stage_text']):
                    if mode is not None:
                        return self._ensure_stage_mode(observation, code, mode)
                    return {**observation, 'stage_verified':True}
                raise ValueError('different_stage_open: return to chapter map before navigation')
            if observation['state'] in ('in_battle','formation','failure','settlement','battle_report'):
                raise ValueError('unsafe_page_for_stage_navigation')
            words = [w for w in observation['words'] if w.get('score',0) >= .85]
            enter = next((w for w in words if w['text'] == '前往章节'),None)
            target = next((w for w in words if w['text'].replace(' ','') == code),None)
            # Stylized hard-stage badges sometimes OCR only the chapter prefix.
            # This is only a candidate click: stage-ready title must still match fully.
            chapter_prefix = code.split('-')[0]
            stage_prefix = code.rpartition('-')[0]
            prefix_matches = [w for w in words if w['text'].rstrip('-') in {chapter_prefix, stage_prefix}]
            if target is None and len(prefix_matches) == 1:
                target = prefix_matches[0]
            if enter:
                self.click_match(enter)
            elif target:
                self.click_match(target)
            elif any(is_stage_code(w['text']) for w in words):
                codes = tuple(sorted(w['text'] for w in words if is_stage_code(w['text'])))
                repeated = repeated + 1 if codes == previous_codes else 0
                previous_codes = codes
                if direction == -1 and (repeated >= 2 or attempt >= 7):
                    direction = 1
                    repeated = 0
                elif direction == 1 and repeated >= 2:
                    break
                if attempt == 17:
                    break
                # Search both directions; the requested stage may precede the current one.
                start,end = (1050,300) if direction == -1 else (300,1050)
                wait(self.controller.post_swipe(start,360,end,360,500))
            else:
                raise ValueError(f'chapter_map_not_verified: evidence={observation["screenshot"]}')
            time.sleep(1)
        raise ValueError('stage_navigation_limit: target not verified')

    def home(self):
        for _ in range(5):
            observation = self.observe()
            state = observation['state']
            if state == 'home':
                return observation
            if state == 'in_battle':
                raise ValueError('battle_active: home recovery does not abandon combat')
            if '离开罗德岛基建' in observation.get('recognized_text', ''):
                wait(self.controller.post_click(843,495))
            elif state in ('settlement','battle_report','failure'):
                # Top-right safe corner used by MAA's results-screen dismissal.
                wait(self.controller.post_click(1135,45))
            elif observation['matches'].get('home_entry'):
                self.click_match(observation['matches']['home_entry'])
            elif observation['matches'].get('menu'):
                self.click_match(observation['matches']['menu'])
            else:
                raise ValueError(f'unknown_page: no safe home target; evidence={observation["screenshot"]}')
            time.sleep(1)
        raise ValueError('recovery_limit: homepage not verified after 5 steps')
