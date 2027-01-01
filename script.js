document.addEventListener('DOMContentLoaded', () => {
  // ===== Конфигурация Supabase =====
  const SUPABASE_URL = 'https://uwuqsvlvptldeaesabif.supabase.co';
  const SUPABASE_ANON_KEY = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InV3dXFzdmx2cHRsZGVhZXNhYmlmIiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTAwNzc0MTUsImV4cCI6MjEwNTY1MzQxNX0.FJPswfe83L57YprUJkSSeyi4u0RMvEXkhnCl9X76RWg';
  const TABLE = 'wishlist_items';
  const SHARE_TABLE = 'shared_lists';

  // Ссылка на мини-апп из BotFather (/newapp): https://t.me/wishlist9_bot/КОРОТКОЕ_ИМЯ
  // Замените APP_NAME на короткое имя вашего мини-аппа.
  const SHARE_APP_LINK = 'https://t.me/wishlist9_bot';

  const sb = window.supabase.createClient(SUPABASE_URL, SUPABASE_ANON_KEY);

  // ===== Telegram WebApp =====
  const tg = window.Telegram?.WebApp;
  if (tg) {
    tg.ready();
    tg.expand();
    // Без этого свайп вниз (в том числе при перетаскивании блока) сворачивает мини-апп
    try { tg.disableVerticalSwipes?.(); } catch (e) { /* старый клиент Telegram */ }
  }

  const haptic = (type = 'medium') => {
    try { tg?.HapticFeedback?.impactOccurred(type); } catch (e) { /* не критично */ }
  };

  function getUserId() {
    const tgUser = tg?.initDataUnsafe?.user;
    if (tgUser?.id) return String(tgUser.id);
    let debugId = localStorage.getItem('debug_user_id');
    if (!debugId) {
      debugId = 'debug_' + Math.random().toString(36).slice(2, 10);
      localStorage.setItem('debug_user_id', debugId);
    }
    return debugId;
  }

  const userId = getUserId();

  // ===== Язык интерфейса =====
  const SETTINGS_TABLE = 'user_settings';
  const LS_LANG = 'wl_lang';
  const LS_HIDE_TOUR = 'wl_hide_tour';
  const LS_SEEN_GUIDE = 'wl_seen_guide';
  const lsGet = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const lsSet = (k, v) => { try { v === null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (e) { /* не критично */ } };

  const cachedLang = lsGet(LS_LANG);
  let lang = window.I18N?.[cachedLang] ? cachedLang : 'en';
  let settings = { lang: window.I18N?.[cachedLang] ? cachedLang : null, hide_tour: lsGet(LS_HIDE_TOUR) === '1', seen_guide: Number(lsGet(LS_SEEN_GUIDE)) || 0 };
  const GUIDE_VERSION = Number(window.guideVersion) || 0;   // из version.js

  function t(key, vars) {
    let text = window.I18N?.[lang]?.[key] ?? window.I18N?.en?.[key] ?? key;
    if (vars) Object.keys(vars).forEach((k) => { text = text.split('{' + k + '}').join(vars[k]); });
    return text;
  }

  const LOCALES = { en: 'en', ua: 'uk', be: 'be' };
  const sortLocale = () => LOCALES[lang] || 'en';

  function applyLang() {
    document.documentElement.lang = LOCALES[lang] || 'en';
    document.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = t(el.dataset.i18n); });
    document.querySelectorAll('[data-i18n-ph]').forEach((el) => { el.placeholder = t(el.dataset.i18nPh); });
    // тексты, которые зависят от состояния окна записи
    if (modalTitle && submitBtn) {
      modalTitle.textContent = editingId ? t('editTitle') : t('createTitle');
      submitBtn.textContent = editingId ? t('save') : t('add');
    }
  }

  // ===== DOM =====
  const plusBtn = document.querySelector('.ostrov');
  const modalOverlay = document.getElementById('modalOverlay');
  const closeModalBtn = document.getElementById('closeModalBtn');
  const modalTitle = document.getElementById('modalTitle');
  const submitBtn = document.getElementById('submitBtn');

  const addForm = document.getElementById('addForm');
  const titleInput = document.getElementById('titleInput');
  const charCounter = document.getElementById('charCounter');
  const numberInput = document.getElementById('numberInput');
  const linkInput = document.getElementById('linkInput');
  const priceStatus = document.getElementById('priceStatus');
  const quantityInput = document.getElementById('quantityInput');
  const totalHint = document.getElementById('totalHint');
  const groupInput = document.getElementById('groupInput');
  const groupPicker = document.getElementById('groupPicker');

  const dropZone = document.getElementById('dropZone');
  const fileInput = document.getElementById('fileInput');
  const uploadPlaceholder = document.getElementById('uploadPlaceholder');
  const cropperContainer = document.getElementById('cropperContainer');
  const cropImage = document.getElementById('cropImage');
  const resetCropBtn = document.getElementById('resetCropBtn');
  const existingPhotoPreview = document.getElementById('existingPhotoPreview');

  const listEl = document.querySelector('.list');
  const sumValueEl = document.getElementById('sumValue');
  const itemCountEl = document.getElementById('itemCount');
  const sortSelect = document.getElementById('searchPriority');
  const viewModeSelect = document.getElementById('viewMode');
  const priceMinInput = document.getElementById('priceMin');
  const priceMaxInput = document.getElementById('priceMax');
  const toastEl = document.getElementById('toast');
  const shareBtn = document.getElementById('sharebtn');
  const shareBar = document.getElementById('shareBar');
  const shareSave = document.getElementById('shareSave');
  const shareCopy = document.getElementById('shareCopy');
  const shareCancel = document.getElementById('shareCancel');
  const viewerNote = document.getElementById('viewerNote');
  const plusImg = document.getElementById('open');

  // ===== Состояние =====
  let items = [];
  let cropper = null;
  let photoChanged = false;
  let editingId = null;
  let editingItem = null;
  let editingPhotoUrl = null;
  let editMode = false;
  let lastDragEnd = 0;
  let sortable = null;
  let shareMode = false;
  // Выбор нескольких записей: удержание карточки = выделить
  const selected = new Set();        // id выделенных записей (строки)
  let holdTimer = null;
  let holdFired = false;             // последнее удержание уже выделило карточку — следующий click игнорируем
  let holdStart = null;
  const SELECT_HOLD_MS = 450;
  let shareToken = null;      // токен уже созданной ссылки (если есть)
  let viewerMode = false;
  const excluded = new Set(); // id записей, которыми не делимся

  // ===== Всплывающая подсказка =====
  let toastTimer = null;
  function showToast(text, ms = 1800) {
    if (!toastEl) return;
    toastEl.textContent = text;
    toastEl.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.remove('show'), ms);
  }

  // ===== Модалка: сброс UI фото =====
  function resetPhotoUI() {
    if (cropper) { cropper.destroy(); cropper = null; }
    fileInput.value = '';
    cropImage.src = '';
    photoChanged = false;
    autoPhoto = false;
    photoReq++;                       // отменяет загрузку фото, которая ещё идёт
    cropperContainer.classList.add('hidden');
    if (existingPhotoPreview) existingPhotoPreview.classList.add('hidden');
    uploadPlaceholder.classList.remove('hidden');
  }

  function openModalForCreate() {
    editingId = null;
    editingItem = null;
    editingPhotoUrl = null;
    addForm.reset();
    charCounter.textContent = '0 / 50';
    groupInput.value = '';
    resetPriceState(null);
    updateTotalHint();
    closeGroupPicker();
    resetPhotoUI();
    modalTitle.textContent = t('createTitle');
    submitBtn.textContent = t('add');
    modalOverlay.classList.remove('hidden');
    tourNotify('create-open');
  }

  function openModalForEdit(item) {
    editingId = item.id;
    editingItem = item;
    editingPhotoUrl = item.photo_url;
    titleInput.value = item.title || '';
    numberInput.value = item.price ?? '';
    quantityInput.value = qtyOf(item);
    linkInput.value = item.link || '';
    groupInput.value = item.group_name || '';
    charCounter.textContent = `${titleInput.value.length} / 50`;
    resetPriceState(item);
    updateTotalHint();
    closeGroupPicker();
    resetPhotoUI();
    if (item.photo_url && existingPhotoPreview) {
      existingPhotoPreview.src = item.photo_url;
      existingPhotoPreview.classList.remove('hidden');
      uploadPlaceholder.classList.add('hidden');
    }
    modalTitle.textContent = t('editTitle');
    submitBtn.textContent = t('save');
    modalOverlay.classList.remove('hidden');
    tourNotify('edit-open');
  }

  function closeModal() {
    closeGroupPicker();
    modalOverlay.classList.add('hidden');
  }

  // Модалка закрывается только крестиком — клик мимо окна больше ничего не закрывает
  closeModalBtn.addEventListener('click', closeModal);

  // ===== Кнопка «+»: тап — создать, удержание — режим редактирования =====
  const PLUS_HOLD_MS = 600;
  let plusTimer = null;
  let plusHoldFired = false;

  function setEditMode(on) {
    editMode = on;
    document.body.classList.toggle('edit-mode', on);
    showToast(on ? t('editOn') : t('editOff'));
    haptic('medium');
    tourNotify(on ? 'edit-on' : 'edit-off');
  }

  plusBtn.addEventListener('pointerdown', () => {
    plusHoldFired = false;
    if (shareMode || viewerMode || selected.size >= 2) return;
    if (tourActive) {                      // удержание «+» в обучении — только на шагах про режим редактирования
      const w = TOUR_STEPS[tourIndex].waitFor;
      if (w !== 'edit-on' && w !== 'edit-off') return;
    }
    clearTimeout(plusTimer);
    plusTimer = setTimeout(() => {
      plusHoldFired = true;
      setEditMode(!editMode);
    }, PLUS_HOLD_MS);
  });
  ['pointerup', 'pointercancel', 'pointerleave'].forEach((ev) => {
    plusBtn.addEventListener(ev, () => clearTimeout(plusTimer));
  });
  plusBtn.addEventListener('contextmenu', (e) => e.preventDefault());
  plusBtn.addEventListener('click', () => {
    if (shareMode) return;
    if (selected.size >= 2) { deleteSelected(); return; } // вместо «+» — корзина
    if (viewerMode) { exitViewer(); return; } // в режиме просмотра на месте «+» стрелка назад
    if (plusHoldFired) return; // это было удержание, а не тап
    // В обучении «+» работает только там, где это нужно шагу: на первом шаге тап открывает окно создания.
    // На шагах «удержите +» простой тап — подсказка; на остальных (например, нижняя панель подсвечена
    // целиком вместе с «+») кнопка просто неактивна, иначе откроется окно, из которого не выйти.
    if (tourActive) {
      const w = TOUR_STEPS[tourIndex].waitFor;
      if (w !== 'create-open') {
        if (w === 'edit-on' || w === 'edit-off') {
          showToast(t('tourHoldHint'), 3000);
          tourTip.classList.remove('faded');
          startTourTimer(tourIndex, false);
        }
        return;
      }
    }
    openModalForCreate();
  });

  // ===== Автоподстановка цены по ссылке =====
  // Пробуем достать цену со страницы магазина. Не вышло — просто просим ввести вручную.
  let priceTouched = false;   // пользователь сам вводил цену — не перезаписываем
  let priceReq = 0;           // номер последнего запроса, чтобы старый ответ не затёрт новый
  let autoPrice = null;       // цена, которую подтянули по ссылке (null — цена вписана вручную)
  let autoLink = '';          // ссылка, с которой эта цена подтянута
  let autoPhoto = false;      // фото сейчас стоит из ссылки (пользователь его не выбирал сам)
  let autoPhotoLink = '';     // ссылка, с которой пробовали взять фото (одну и ту же дважды не пробуем)
  let photoReq = 0;

  function setPriceStatus(text) {
    if (priceStatus) priceStatus.textContent = text || '';
  }

  function resetPriceState(item) {
    priceTouched = false;
    priceReq++;
    setPriceStatus('');
    // При редактировании «автоцена» сохраняется, пока не изменили ни цену, ни ссылку
    autoPrice = item && item.price_auto ? Number(item.price) : null;
    autoLink = item && item.price_auto ? (item.link || '') : '';
    autoPhotoLink = '';
  }

  numberInput.addEventListener('input', () => { priceTouched = true; setPriceStatus(''); updateTotalHint(); });
  quantityInput.addEventListener('input', updateTotalHint);

  // Количество: целое число от 1 до 999; пусто / 0 / мусор -> 1
  function clampQty(v) {
    const n = Math.floor(Number(v));
    return Number.isFinite(n) && n >= 1 ? Math.min(n, 999) : 1;
  }

  // Под ценой показываем итог, если штук больше одной
  function updateTotalHint() {
    const qty = clampQty(quantityInput.value);
    const price = Number(numberInput.value) || 0;
    totalHint.textContent = qty > 1 && price > 0
      ? t('totalHint', { qty, price, total: Math.round(qty * price * 100) / 100 })
      : '';
  }

  // Можно ли сейчас подставить фото из ссылки: своё не выбрано и нет сохранённого
  // (фото, подставленное с прежней ссылки, заменить можно)
  function canAutoPhoto(link, ignoreTried = false) {
    if (!ignoreTried && link === autoPhotoLink) return false;
    if (autoPhoto) return true;
    return !photoChanged && !editingPhotoUrl && !cropper;
  }

  function showInCropper(dataUrl) {
    cropImage.src = dataUrl;
    uploadPlaceholder.classList.add('hidden');
    if (existingPhotoPreview) existingPhotoPreview.classList.add('hidden');
    cropperContainer.classList.remove('hidden');
    photoChanged = true;
    if (cropper) cropper.destroy();
    cropper = new Cropper(cropImage, {
      aspectRatio: 1,
      viewMode: 1,
      autoCropArea: 1,
      responsive: true
    });
  }

  // Пытаемся взять фото по ссылке. Любая неудача — молча: человек просто добавит фото сам.
  async function tryPhotoFromLink(imageUrl, link) {
    const myPhoto = ++photoReq;
    try {
      const res = await fetch('/api/image?url=' + encodeURIComponent(imageUrl) + '&ref=' + encodeURIComponent(link));
      if (!res.ok) return;
      const blob = await res.blob();
      if (!blob.type.startsWith('image/')) return;
      const dataUrl = await blobToBase64(blob);
      if (myPhoto !== photoReq || !canAutoPhoto(link, true) || linkInput.value.trim() !== link) return;
      showInCropper(dataUrl);
      autoPhoto = true;
      showToast(t('photoFilled'), 3000);
    } catch (e) { /* нет сети / картинка недоступна */ }
  }

  async function fetchPriceFromLink() {
    const link = linkInput.value.trim();
    const myReq = ++priceReq;
    if (!/^https?:\/\//i.test(link)) { setPriceStatus(''); return; }
    // Цена: вписанную вручную не трогаем; подтянутую с прежней ссылки можно обновить.
    const wantPrice = !priceTouched
      && !(Number(numberInput.value) > 0 && autoPrice === null)
      && !(autoPrice !== null && link === autoLink);
    const wantPhoto = canAutoPhoto(link);
    // Ничего не делаем — и не трогаем строку статуса: если она исчезнет, вёрстка прыгнет
    // (например, при потере фокуса полем ссылки как раз в момент нажатия на «Undo»).
    if (!wantPrice && !wantPhoto) return;

    setPriceStatus(wantPrice ? t('priceLooking') : '');
    let data = null;
    try {
      const res = await fetch('/api/price?url=' + encodeURIComponent(link));
      data = await res.json();
    } catch (e) { /* сеть или функция недоступны — как будто цену не нашли */ }
    if (myReq !== priceReq) return;                            // ссылка уже сменилась

    if (wantPhoto) {
      autoPhotoLink = link;
      if (data && data.image) tryPhotoFromLink(data.image, link);
    }
    if (!wantPrice) return;
    if (priceTouched) { setPriceStatus(''); return; }          // успел ввести сам

    if (data && data.price) {
      numberInput.value = data.price;
      updateTotalHint();
      autoPrice = data.price;
      autoLink = link;
      setPriceStatus(t('priceFilled'));
    } else {
      // цена от предыдущей ссылки к новой уже не относится
      if (autoPrice !== null) { numberInput.value = ''; autoPrice = null; autoLink = ''; }
      setPriceStatus(t('priceFail'));
    }
  }

  linkInput.addEventListener('change', fetchPriceFromLink);
  linkInput.addEventListener('paste', () => setTimeout(fetchPriceFromLink, 0));

  // ===== Счётчик символов =====
  titleInput.addEventListener('input', () => {
    const len = titleInput.value.length;
    charCounter.textContent = `${len} / 50`;
    charCounter.classList.toggle('limit-reached', len >= 50);
  });

  // ===== Поле группы: тап — вводить новую, удержание — выбрать из существующих =====
  const GROUP_HOLD_MS = 450;
  let groupTimer = null;
  let groupHoldFired = false;
  let groupPointerType = 'mouse';

  function getGroupNames() {
    const counts = new Map();
    items.forEach((it) => {
      const g = (it.group_name || '').trim();
      if (g) counts.set(g, (counts.get(g) || 0) + 1);
    });
    return [...counts.entries()].sort((a, b) => a[0].localeCompare(b[0], sortLocale()));
  }

  function closeGroupPicker() {
    groupPicker.classList.add('hidden');
    groupPicker.innerHTML = '';
  }

  function openGroupPicker() {
    const current = groupInput.value.trim();
    groupPicker.innerHTML = '';

    const addOption = (label, value, count) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'group-option';
      if (current === value) btn.classList.add('active');

      const nameEl = document.createElement('span');
      nameEl.className = 'group-option-name';
      nameEl.textContent = label;
      btn.appendChild(nameEl);

      if (count) {
        const countEl = document.createElement('span');
        countEl.className = 'group-option-count';
        countEl.textContent = count;
        btn.appendChild(countEl);
      }

      btn.addEventListener('click', () => {
        groupInput.value = value;
        closeGroupPicker();
      });
      groupPicker.appendChild(btn);
    };

    addOption(t('groupNone'), '', '');
    const names = getGroupNames();
    if (names.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'group-empty';
      empty.textContent = t('groupEmpty');
      groupPicker.appendChild(empty);
    } else {
      names.forEach(([name, count]) => addOption(name, name, String(count)));
    }

    groupPicker.classList.remove('hidden');
    groupPicker.scrollIntoView({ block: 'nearest' });
  }

  groupInput.addEventListener('pointerdown', (e) => {
    groupHoldFired = false;
    groupPointerType = e.pointerType || 'mouse';
    closeGroupPicker();
    clearTimeout(groupTimer);
    groupTimer = setTimeout(() => {
      groupHoldFired = true;
      groupInput.blur(); // не держим клавиатуру открытой, пока выбираем из списка
      openGroupPicker();
      haptic('light');
    }, GROUP_HOLD_MS);
  });
  ['pointerup', 'pointercancel', 'pointerleave'].forEach((ev) => {
    groupInput.addEventListener(ev, () => clearTimeout(groupTimer));
  });
  // На телефоне долгое нажатие вызывает системное меню — подавляем его, на ПК правый клик не трогаем
  groupInput.addEventListener('contextmenu', (e) => {
    if (groupHoldFired || groupPointerType === 'touch') e.preventDefault();
  });
  // После удержания не даём телефону поставить курсор и поднять клавиатуру
  groupInput.addEventListener('touchend', (e) => {
    if (groupHoldFired) e.preventDefault();
  }, { passive: false });
  groupInput.addEventListener('focus', () => {
    if (groupHoldFired) groupInput.blur();
  });
  groupInput.addEventListener('input', closeGroupPicker);

  // Клик в любом другом месте закрывает список групп
  document.addEventListener('pointerdown', (e) => {
    if (groupPicker.classList.contains('hidden')) return;
    if (groupPicker.contains(e.target) || e.target === groupInput) return;
    closeGroupPicker();
  });

  // ===== Выбор и кроп фото =====
  dropZone.addEventListener('click', (e) => {
    if (e.target !== resetCropBtn && !cropperContainer.contains(e.target)) {
      fileInput.click();
    }
  });

  fileInput.addEventListener('change', (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (event) => {
      photoReq++;            // фото, которое ещё грузилось по ссылке, больше не нужно
      showInCropper(event.target.result);
      autoPhoto = false;     // это уже выбор самого человека
    };
    reader.readAsDataURL(file);
  });

  resetCropBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    resetPhotoUI();
  });

  function getCroppedBlob() {
    return new Promise((resolve, reject) => {
      if (!cropper) return resolve(null);
      cropper.getCroppedCanvas({ width: 600, height: 600 }).toBlob((blob) => {
        blob ? resolve(blob) : reject(new Error('Не удалось обработать изображение'));
      }, 'image/jpeg', 0.85);
    });
  }

  // ===== Загрузка фото через серверную функцию Vercel =====
  function blobToBase64(blob) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onloadend = () => resolve(reader.result);
      reader.onerror = reject;
      reader.readAsDataURL(blob);
    });
  }

  async function uploadPhoto(blob, itemId) {
    const path = `${userId}/${itemId}.jpg`;
    const base64 = await blobToBase64(blob);

    const res = await fetch('/api/upload', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ image: base64, path })
    });

    const result = await res.json();
    if (!res.ok) throw new Error(result.error || 'Upload failed');

    return result.url;
  }

  // ===== Загрузка списка из Supabase =====
  async function loadItems(opts = {}) {
    const { data, error } = await sb
      .from(TABLE)
      .select('*')
      .eq('user_id', userId)
      .order('created_at', { ascending: false });

    if (error) {
      console.error(error);
      return;
    }
    items = data || [];
    renderList();
    if (opts.checkPrices) checkPrices();
  }

  // ===== Обновление цен при открытии мини-аппа =====
  // Проверяются только записи, у которых цену удалось подтянуть по ссылке (price_auto),
  // и не чаще, чем раз в PRICE_RECHECK_MS. За один заход — не больше PRICE_CHECK_MAX штук.
  const PRICE_RECHECK_MS = 6 * 60 * 60 * 1000;
  const PRICE_CHECK_MAX = 10;
  const PRICE_CHECK_PARALLEL = 3;

  async function checkPrices() {
    if (viewerMode) return;
    const now = Date.now();
    const due = items
      .filter((it) => it.price_auto && /^https?:\/\//i.test(it.link || '')
        && (!it.price_checked_at || now - Date.parse(it.price_checked_at) > PRICE_RECHECK_MS))
      .sort((a, b) => (Date.parse(a.price_checked_at) || 0) - (Date.parse(b.price_checked_at) || 0))
      .slice(0, PRICE_CHECK_MAX);
    if (due.length === 0) return;

    const changes = [];
    let next = 0;
    async function worker() {
      while (next < due.length) {
        const it = due[next++];
        const link = it.link;
        let data = null;
        try {
          const res = await fetch('/api/price?url=' + encodeURIComponent(link));
          data = await res.json();
        } catch (e) { /* не вышло — попробуем при следующем входе */ }
        if (!data || !data.price) continue;
        // запись могли успеть изменить или перезагрузить, пока шёл запрос
        if (!items.includes(it) || it.link !== link || editingId === it.id) continue;

        const old = Number(it.price) || 0;
        const patch = { price_checked_at: new Date().toISOString() };
        if (data.price !== old) patch.price = data.price;
        const { error } = await sb.from(TABLE).update(patch).eq('id', it.id).eq('user_id', userId);
        if (error) { console.error(error); continue; }
        Object.assign(it, patch);
        if (patch.price !== undefined) changes.push({ title: it.title, from: old, to: data.price });
      }
    }
    await Promise.all(Array.from({ length: Math.min(PRICE_CHECK_PARALLEL, due.length) }, worker));

    if (changes.length === 0) return;
    if (modalOverlay.classList.contains('hidden')) renderList();
    showToast(
      changes.length === 1
        ? t('priceUpdated', { title: changes[0].title, from: changes[0].from, to: changes[0].to })
        : t('pricesUpdated', { n: changes.length }),
      4500
    );
  }

  // ===== Фильтр по цене =====
  priceMinInput.addEventListener('input', () => renderList(true));
  priceMaxInput.addEventListener('input', () => renderList(true));

  function getPriceRange() {
    const min = priceMinInput.value === '' ? null : Number(priceMinInput.value);
    const max = priceMaxInput.value === '' ? null : Number(priceMaxInput.value);
    return { min, max };
  }

  function inRange(price, range) {
    if (range.min !== null && price < range.min) return false;
    if (range.max !== null && price > range.max) return false;
    return true;
  }

  sortSelect.addEventListener('change', () => renderList(true));
  viewModeSelect.addEventListener('change', () => renderList(true));

  // ===== Группы и порядок =====
  // «Блок верхнего уровня» (unit) — это либо группа целиком, либо одиночная запись.
  // Именно такие блоки можно перетаскивать. Позиция блока хранится в sort_order:
  // у всех записей одной группы он одинаковый.
  // Количество штук (старые записи без количества — 1 шт.)
  const qtyOf = (it) => clampQty(it.quantity);
  // Всё, что считается по цене (суммы, фильтр, сортировка), берёт итог: цена за штуку × количество
  const priceOf = (it) => Math.round((Number(it.price) || 0) * qtyOf(it) * 100) / 100;
  const orderOf = (it) => Number(it.sort_order) || 0;
  const createdMs = (it) => Date.parse(it.created_at) || 0;

  function sumPrices(arr) {
    return arr.reduce((acc, it) => acc + priceOf(it), 0);
  }

  function buildUnits(all) {
    const groups = new Map();
    const units = [];
    all.forEach((it) => {
      const g = (it.group_name || '').trim();
      if (!g) {
        units.push({ type: 'item', key: 'i:' + it.id, item: it, pos: orderOf(it), newest: createdMs(it) });
        return;
      }
      if (!groups.has(g)) groups.set(g, []);
      groups.get(g).push(it);
    });
    groups.forEach((arr, name) => {
      units.push({
        type: 'group',
        key: 'g:' + name,
        name,
        items: arr,
        pos: Math.min(...arr.map(orderOf)),
        newest: Math.max(...arr.map(createdMs))
      });
    });
    return units;
  }

  // Ручной порядок: по позиции, при равенстве сначала группы, затем новые
  function compareManual(a, b) {
    if (a.pos !== b.pos) return a.pos - b.pos;
    if (a.type !== b.type) return a.type === 'group' ? -1 : 1;
    return b.newest - a.newest;
  }

  function groupPosition(name, exceptId) {
    const members = items.filter((it) => (it.group_name || '').trim() === name && it.id !== exceptId);
    return members.length ? Math.min(...members.map(orderOf)) : null;
  }

  // Новая запись попадает наверх списка, а в существующую группу — на место этой группы
  function sortOrderForNew(groupName) {
    if (groupName) {
      const pos = groupPosition(groupName);
      if (pos !== null) return pos;
    }
    return items.length ? Math.min(...items.map(orderOf)) - 1 : 0;
  }

  // ===== Автосортировка (когда выбран не Base) =====
  function sortItemsByMode(arr, mode) {
    const copy = [...arr];
    switch (mode) {
      case 'high':
        copy.sort((a, b) => (a.title || '').localeCompare(b.title || '', sortLocale()));
        break;
      case 'medium':
        copy.sort((a, b) => (b.title || '').localeCompare(a.title || '', sortLocale()));
        break;
      case 'low':
        copy.sort((a, b) => priceOf(a) - priceOf(b));
        break;
      case 'low2':
        copy.sort((a, b) => priceOf(b) - priceOf(a));
        break;
      default:
        break;
    }
    return copy;
  }

  const unitTitle = (u) => (u.type === 'group' ? u.name : (u.item.title || ''));
  const unitPrice = (u) => (u.type === 'group' ? u.total : priceOf(u.item));

  const unitComparators = {
    high: (a, b) => unitTitle(a).localeCompare(unitTitle(b), sortLocale()),
    medium: (a, b) => unitTitle(b).localeCompare(unitTitle(a), sortLocale()),
    low: (a, b) => unitPrice(a) - unitPrice(b),
    low2: (a, b) => unitPrice(b) - unitPrice(a)
  };

  // ===== Рендер карточки/группы =====
  function createCardElement(item) {
    const card = document.createElement('div');
    card.className = 'block_r';
    card.dataset.id = item.id;

    card.innerHTML = `
      <img class="photo" src="${item.photo_url || './media/notimg.svg'}" draggable="false" loading="lazy" decoding="async" />
      <div class="stovb">
        <p>${escapeHtml(item.title || '')}</p>
        <p>${priceOf(item)}<span class="currency-symbol">¤</span>${qtyOf(item) > 1 ? `<span class="qty">×${qtyOf(item)}</span>` : ''}</p>
      </div>
      <button class="delete-btn"><img src="./media/trash_of.svg" draggable="false" /></button>
    `;

    card.addEventListener('pointerdown', (e) => {
      holdFired = false;
      clearTimeout(holdTimer);
      if (e.button > 0 || e.target.closest('.delete-btn')) return;
      if (shareMode || viewerMode || tourActive || dragging) return;
      holdStart = { x: e.clientX, y: e.clientY };
      holdTimer = setTimeout(() => {
        holdFired = true;
        if (!selected.has(String(item.id))) toggleSelected([item], true);
        else haptic('light');
      }, SELECT_HOLD_MS);
    });
    card.addEventListener('pointermove', (e) => {
      if (!holdTimer || !holdStart) return;
      if (Math.abs(e.clientX - holdStart.x) > 8 || Math.abs(e.clientY - holdStart.y) > 8) clearTimeout(holdTimer);
    });
    ['pointerup', 'pointercancel', 'pointerleave'].forEach((ev) => {
      card.addEventListener(ev, () => clearTimeout(holdTimer));
    });

    card.addEventListener('click', (e) => {
      if (e.target.closest('.delete-btn')) return;
      if (holdFired) { holdFired = false; return; }   // это было удержание, а не тап
      if (Date.now() - lastDragEnd < 400) return; // клик сразу после перетаскивания игнорируем
      if (selected.size > 0 && !shareMode && !viewerMode) {
        toggleSelected([item]);
        return;
      }
      if (shareMode) {
        toggleExcluded([item]);
        return;
      }
      if (editMode && !viewerMode) {
        openModalForEdit(item);
        return;
      }
      if (tourActive) return; // во время обучения ссылки не открываем
      if (item.link) {
        if (tg) tg.openLink(item.link);
        else window.open(item.link, '_blank');
      }
    });

    card.querySelector('.delete-btn').addEventListener('click', (e) => {
      e.stopPropagation();
      deleteItem(item.id);
    });

    return card;
  }

  function createGroupBlock(name, groupItemsArr, total) {
    const block = document.createElement('div');
    block.className = 'group-block';

    const header = document.createElement('div');
    header.className = 'group-header';
    header.innerHTML = `
      <span class="group-name">${escapeHtml(name)}</span>
      <span class="group-total">${total}<span class="currency-symbol">¤</span></span>
    `;
    header.addEventListener('click', () => {
      if (shareMode) toggleExcluded(groupItemsArr);
      else if (selected.size > 0 && !viewerMode) toggleSelected(groupItemsArr);
    });
    block.appendChild(header);

    groupItemsArr.forEach((item) => {
      block.appendChild(createCardElement(item));
    });

    return block;
  }

  // ===== Основной рендер списка =====
  // Блоки верхнего уровня (группа или одиночная запись) рисуются порциями:
  // первая порция сразу, остальные — по мере прокрутки. Суммы и счётчик считаются по всему списку.
  const RENDER_BATCH = 20;
  let renderedCount = RENDER_BATCH;
  let visibleUnits = [];     // все видимые блоки в текущем порядке (не только нарисованные)
  let dragging = false;

  function renderList(resetPaging = false) {
    if (resetPaging === true) renderedCount = RENDER_BATCH;
    const mode = sortSelect.value;       // a1 (Base, ручной порядок) / high / medium / low / low2
    const view = viewModeSelect.value;   // all / groupsOnly / individualOnly
    const range = getPriceRange();
    const scrollTop = listEl.scrollTop;
    listEl.innerHTML = '';

    // 1. Что показываем (фильтр по виду и цене)
    let visible = [];
    buildUnits(items).sort(compareManual).forEach((u) => {
      if (u.type === 'group') {
        if (view === 'individualOnly') return;
        if (view === 'groupsOnly') {
          // только группы: цена проверяется по сумме всей группы
          const total = sumPrices(u.items);
          if (!inRange(total, range)) return;
          visible.push({ ...u, shown: u.items, total });
        } else {
          // все: цена проверяется по каждой записи отдельно
          const shown = u.items.filter((it) => inRange(priceOf(it), range));
          if (shown.length === 0) return;
          visible.push({ ...u, shown, total: sumPrices(shown) });
        }
      } else {
        if (view === 'groupsOnly') return;
        if (!inRange(priceOf(u.item), range)) return;
        visible.push(u);
      }
    });

    // 2. В каком порядке: Base = ручной (перетаскиванием), остальное — автосортировка
    const manual = mode === 'a1';
    const cmp = unitComparators[mode];
    if (cmp) {
      const groupsPart = visible.filter((u) => u.type === 'group').sort(cmp);
      const itemsPart = visible.filter((u) => u.type === 'item').sort(cmp);
      visible = [...groupsPart, ...itemsPart];
    }

    // 3. Считаем по всему списку, рисуем только первую порцию
    let shownSum = 0;
    let shownCount = 0;
    visibleUnits = visible.map((u) => {
      if (u.type === 'group') {
        shownSum += u.total;
        shownCount += u.shown.length;
        return { ...u, ordered: sortItemsByMode(u.shown, mode) };
      }
      shownSum += priceOf(u.item);
      shownCount += 1;
      return { ...u, ordered: [u.item] };
    });
    renderedCount = Math.max(renderedCount, RENDER_BATCH);
    visibleUnits.slice(0, renderedCount).forEach(appendUnit);
    renderedCount = Math.min(renderedCount, visibleUnits.length);

    listEl.scrollTop = scrollTop;
    sumValueEl.textContent = shownSum.toLocaleString('ru-RU');
    if (itemCountEl) itemCountEl.textContent = `${shownCount}/${items.length}`;

    // выделенное, что пропало (удалено / скрыто фильтром), снимаем
    if (selected.size) {
      const shownIds = new Set();
      visibleUnits.forEach((u) => (u.type === 'group' ? u.shown : [u.item]).forEach((it) => shownIds.add(String(it.id))));
      [...selected].forEach((id) => { if (!shownIds.has(id)) selected.delete(id); });
    }
    updateSelectionUI();
    applyShareMarks();
    fillIfShort();

    // Перетаскивание имеет смысл только в ручном порядке (и не при шаринге / просмотре чужого списка)
    if (sortable) sortable.option('disabled', !manual || shareMode || viewerMode);
  }

  function appendUnit(u) {
    const el = u.type === 'group'
      ? createGroupBlock(u.name, u.ordered, u.total)
      : createCardElement(u.item);
    el.dataset.unit = u.key;
    el.classList.add('sortable-unit');
    listEl.appendChild(el);
  }

  function renderMore() {
    if (dragging || renderedCount >= visibleUnits.length) return false;
    const upTo = Math.min(renderedCount + RENDER_BATCH, visibleUnits.length);
    visibleUnits.slice(renderedCount, upTo).forEach(appendUnit);
    renderedCount = upTo;
    applyShareMarks();
    applySelectMarks();
    return true;
  }

  // Если блоков не хватает, чтобы заполнить экран (прокрутки нет) — дорисовываем ещё
  function fillIfShort() {
    while (listEl.scrollHeight <= listEl.clientHeight + 200 && renderMore()) { /* ещё порция */ }
  }

  listEl.addEventListener('scroll', () => {
    if (listEl.scrollTop + listEl.clientHeight >= listEl.scrollHeight - 400) renderMore();
  });

  // ===== Выбор нескольких записей =====
  function applySelectMarks() {
    listEl.querySelectorAll('.block_r').forEach((card) => {
      card.classList.toggle('selected', selected.has(card.dataset.id));
    });
  }

  // Подписи и кнопки в режиме выбора: «Поділитись» → «Відпустити», «+» → корзина (от 2 записей),
  // внизу — цена и количество только выделенного
  function updateSelectionUI() {
    const on = selected.size > 0;
    document.body.classList.toggle('select-mode', on);
    shareBtn.dataset.i18n = on ? 'release' : 'share';
    shareBtn.textContent = t(shareBtn.dataset.i18n);

    const trash = selected.size >= 2;
    plusBtn.classList.toggle('trash', trash);
    if (!viewerMode) plusImg.src = trash ? './media/trash_of.svg' : './media/plus.svg';

    if (on) {
      let sum = 0;
      items.forEach((it) => { if (selected.has(String(it.id))) sum += priceOf(it); });
      sumValueEl.textContent = sum.toLocaleString('ru-RU');
      if (itemCountEl) itemCountEl.textContent = `${selected.size}/${items.length}`;
    }
    applySelectMarks();
  }

  function toggleSelected(list, forceOn) {
    const ids = list.map((it) => String(it.id));
    const allOn = ids.every((id) => selected.has(id));
    const add = forceOn === true ? true : !allOn;
    ids.forEach((id) => (add ? selected.add(id) : selected.delete(id)));
    if (editMode && add) { editMode = false; document.body.classList.remove('edit-mode'); }
    haptic(add ? 'medium' : 'light');
    if (selected.size === 0) { renderList(); return; }  // вернуть обычные суммы и счётчик
    updateSelectionUI();
  }

  function clearSelection() {
    if (!selected.size) return;
    selected.clear();
    renderList();
  }

  async function deleteSelected() {
    if (viewerMode || shareMode || tourActive || selected.size === 0) return;
    const ids = [...selected];
    if (!confirm(t('confirmDeleteMany', { n: ids.length }))) return;
    const { error } = await sb.from(TABLE).delete().in('id', ids).eq('user_id', userId);
    if (error) {
      console.error(error);
      alert(t('errDelete'));
      return;
    }
    selected.clear();
    await loadItems();
  }

  // ===== Поделиться списком (снимок) =====
  // Помечаем исключённые записи и группы, у которых исключены все видимые записи
  function applyShareMarks() {
    listEl.querySelectorAll('.block_r').forEach((card) => {
      card.classList.toggle('share-off', shareMode && excluded.has(card.dataset.id));
    });
    listEl.querySelectorAll('.group-block').forEach((block) => {
      const cards = [...block.querySelectorAll('.block_r')];
      const allOff = cards.length > 0 && cards.every((c) => excluded.has(c.dataset.id));
      block.classList.toggle('share-off', shareMode && allOff);
    });
  }

  // Тап по записи — убрать/вернуть её; тап по заголовку группы — то же для всей группы
  function toggleExcluded(list) {
    const ids = list.map((it) => String(it.id));
    const allOff = ids.every((id) => excluded.has(id));
    ids.forEach((id) => (allOff ? excluded.delete(id) : excluded.add(id)));
    haptic('light');
    applyShareMarks();
  }

  // Подпись главной кнопки: «Создать» (ссылки ещё нет) или «Обновить» (ссылка уже есть, обновим ту же)
  function setShareLabels(hasLink) {
    shareSave.dataset.i18n = hasLink ? 'shareUpdate' : 'shareCreate';
    shareSave.textContent = t(shareSave.dataset.i18n);
    shareCopy.classList.toggle('hidden', !hasLink);
  }

  async function enterShareMode() {
    if (viewerMode || shareMode) return;
    if (editMode) { editMode = false; document.body.classList.remove('edit-mode'); }
    filterPanel.classList.add('hidden');
    excluded.clear();
    shareToken = null;
    shareMode = true;
    document.body.classList.add('share-mode');
    setShareLabels(false);
    shareBar.classList.remove('hidden');
    renderList();
    tourNotify('share-on');

    // Есть ли уже ссылка? Если да — «Обновить» + «Скопировать», а скрытое в прошлый раз сразу отмечено
    try {
      const row = await fetchShareRow();
      if (!shareMode || !row) return;
      shareToken = row.token;
      setShareLabels(true);
      if (excluded.size === 0 && Array.isArray(row.excluded)) {
        const now = new Set(items.map((it) => String(it.id)));
        row.excluded.map(String).filter((id) => now.has(id)).forEach((id) => excluded.add(id));
        applyShareMarks();
      }
    } catch (e) { console.warn('share: could not read the existing link', e); }
  }

  function exitShareMode() {
    shareMode = false;
    excluded.clear();
    document.body.classList.remove('share-mode');
    shareBar.classList.add('hidden');
    shareSave.disabled = false;
    shareCopy.disabled = false;
    renderList();
  }

  // Что видно на экране (с учётом фильтров и порядка), минус исключённое
  function buildSnapshot() {
    const out = [];
    visibleUnits.forEach((u, unitIndex) => {
      u.ordered.forEach((it) => {
        if (excluded.has(String(it.id))) return;
        out.push({
          title: it.title || '',
          price: Number(it.price) || 0,
          quantity: qtyOf(it),
          link: it.link || '',
          photo_url: it.photo_url || null,
          group_name: (it.group_name || '').trim() || null,
          sort_order: unitIndex
        });
      });
    });
    return out;
  }

  function makeToken() {
    if (window.crypto?.randomUUID) return crypto.randomUUID().replace(/-/g, '');
    return Array.from({ length: 32 }, () => Math.floor(Math.random() * 16).toString(16)).join('');
  }

  // Строка владельца в shared_lists. Если колонки excluded ещё нет (не выполнен SQL) — читаем без неё.
  async function fetchShareRow() {
    let r = await sb.from(SHARE_TABLE).select('token, excluded').eq('owner_id', userId).maybeSingle();
    if (r.error) r = await sb.from(SHARE_TABLE).select('token').eq('owner_id', userId).maybeSingle();
    if (r.error) throw r.error;
    return r.data;
  }

  // Одна постоянная ссылка на владельца: повторный Share обновляет то, что она показывает
  async function saveSnapshot(snapshot, excludedIds) {
    const existing = await fetchShareRow();
    const token = existing?.token || makeToken();
    const row = { owner_id: userId, token, items: snapshot, updated_at: new Date().toISOString() };
    let { error } = await sb.from(SHARE_TABLE).upsert({ ...row, excluded: excludedIds }, { onConflict: 'owner_id' });
    if (error) ({ error } = await sb.from(SHARE_TABLE).upsert(row, { onConflict: 'owner_id' }));   // без колонки excluded
    if (error) throw error;
    return { link: `${SHARE_APP_LINK}?startapp=${token}`, existed: !!existing?.token };
  }

  // Копирование: сначала современный способ (работает и после await), затем запасные
  async function copyText(linkPromise) {
    try {
      if (window.ClipboardItem && navigator.clipboard?.write) {
        const blob = linkPromise.then((t) => new Blob([t], { type: 'text/plain' }));
        await navigator.clipboard.write([new ClipboardItem({ 'text/plain': blob })]);
        return true;
      }
    } catch (e) { /* пробуем дальше */ }

    const text = await linkPromise;
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (e) { /* пробуем дальше */ }

    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.cssText = 'position:fixed;top:0;left:0;opacity:0';
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      if (ok) return true;
    } catch (e) { /* пробуем дальше */ }

    window.prompt(t('copyPrompt'), text);
    return true;
  }

  // «Создать / Обновить ссылку»: сохраняем снимок под тем же токеном и копируем ссылку
  async function finishShare() {
    const snapshot = buildSnapshot();
    if (snapshot.length === 0) {
      showToast(t('nothingShare'));
      return;
    }
    shareSave.disabled = true;
    shareCopy.disabled = true;
    try {
      let existed = false;
      const linkPromise = saveSnapshot(snapshot, Array.from(excluded).map(String)).then((r) => { existed = r.existed; return r.link; });
      linkPromise.catch(() => {}); // ошибку обработаем ниже
      await copyText(linkPromise);
      exitShareMode();
      showToast(existed ? t('linkUpdated') : t('linkCopied'));
      tourNotify('share-done');
    } catch (err) {
      console.error(err);
      shareSave.disabled = false;
      shareCopy.disabled = false;
      showToast(t('linkFail'));
    }
  }

  // «Скопировать ссылку»: ничего не меняем, просто копируем уже существующую
  async function copyExistingLink() {
    if (!shareToken) return;
    await copyText(Promise.resolve(`${SHARE_APP_LINK}?startapp=${shareToken}`));
    exitShareMode();
    showToast(t('linkCopied'));
  }

  shareBtn.addEventListener('click', () => {
    if (selected.size > 0) { clearSelection(); return; }   // в режиме выбора кнопка «Відпустити»
    if (viewerMode || shareMode) return;   // в режиме выбора завершают кнопки панели
    enterShareMode();
  });
  shareSave.addEventListener('click', finishShare);
  shareCopy.addEventListener('click', copyExistingLink);
  shareCancel.addEventListener('click', exitShareMode);

  // ===== Просмотр чужого списка (открыт по ссылке) =====
  function getStartParam() {
    const fromTg = tg?.initDataUnsafe?.start_param;
    if (fromTg) return fromTg;
    const q = new URLSearchParams(location.search);
    return q.get('startapp') || q.get('tgWebAppStartParam') || '';
  }

  function enterViewer() {
    selected.clear();
    viewerMode = true;
    document.body.classList.add('viewer-mode');
    viewerNote.classList.remove('hidden');
    plusImg.src = './media/undo.svg';
  }

  async function exitViewer() {
    viewerMode = false;
    document.body.classList.remove('viewer-mode');
    viewerNote.classList.add('hidden');
    plusImg.src = './media/plus.svg';
    plusBtn.classList.remove('trash');
    await loadItems();
  }

  async function loadShared(token) {
    if (!/^[A-Za-z0-9_-]{8,128}$/.test(token)) return false;
    const { data, error } = await sb
      .from(SHARE_TABLE)
      .select('items')
      .eq('token', token)
      .maybeSingle();
    if (error || !data || !Array.isArray(data.items)) return false;

    items = data.items.map((it, i) => ({ ...it, id: 's' + i, created_at: null }));
    enterViewer();
    renderList();
    return true;
  }

  function escapeHtml(str) {
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
  }

  // ===== Перетаскивание блоков =====
  function initSortable() {
    if (!window.Sortable) {
      console.warn('SortableJS не загрузился — перетаскивание отключено');
      return;
    }
    sortable = new Sortable(listEl, {
      draggable: '.sortable-unit',     // только блоки верхнего уровня; карточка в группе тянет всю группу
      filter: '.delete-btn',           // кнопка удаления не начинает перетаскивание
      preventOnFilter: false,
      animation: 150,
      forceFallback: true,             // один и тот же механизм на телефоне и на ПК
      fallbackTolerance: 5,            // мелкая дрожь мыши — это клик, а не перетаскивание
      delay: 250,                      // на телефоне сначала удержание, чтобы список можно было скроллить
      delayOnTouchOnly: true,
      touchStartThreshold: 8,
      ghostClass: 'drag-ghost',
      chosenClass: 'drag-chosen',
      onStart: () => { dragging = true; },
      onEnd: onSortEnd
    });
  }

  async function onSortEnd(evt) {
    dragging = false;
    lastDragEnd = Date.now();
    clearTimeout(holdTimer);
    holdFired = false;
    // Пока есть выделение, тянется всё выделенное; невыделенная карточка присоединяется к нему
    const multi = selected.size > 0 && evt.item && evt.item.classList.contains('sortable-unit');
    if (multi) {
      const cards = [...evt.item.querySelectorAll('.block_r'), ...(evt.item.classList.contains('block_r') ? [evt.item] : [])];
      if (!cards.some((c) => selected.has(c.dataset.id))) cards.forEach((c) => selected.add(c.dataset.id));
    }
    if (multi) { await onSortEndMulti(evt.item.dataset.unit); return; }
    if (evt.oldIndex === evt.newIndex) return;
    // На экране — переставленная первая порция; ещё не нарисованные блоки идут за ней как были
    const domKeys = [...listEl.children].map((el) => el.dataset.unit).filter(Boolean);
    const inDom = new Set(domKeys);
    const visibleKeys = [...domKeys, ...visibleUnits.map((u) => u.key).filter((k) => !inDom.has(k))];
    const byKey = new Map(visibleUnits.map((u) => [u.key, u]));
    visibleUnits = visibleKeys.map((k) => byKey.get(k)).filter(Boolean);
    await saveOrder(visibleKeys);
    tourNotify('dragged');
  }

  // Перетащили выделенную запись: все блоки с выделенными записями переезжают к ней, сохраняя свой порядок
  async function onSortEndMulti(draggedKey) {
    const domKeys = [...listEl.children].map((el) => el.dataset.unit).filter(Boolean);
    const inDom = new Set(domKeys);
    const keys = [...domKeys, ...visibleUnits.map((u) => u.key).filter((k) => !inDom.has(k))];
    const byKey = new Map(visibleUnits.map((u) => [u.key, u]));
    const hasSel = (u) => u && (u.type === 'group' ? u.shown : [u.item]).some((it) => selected.has(String(it.id)));
    // порядок выделенных блоков — как был до перетаскивания
    const before = visibleUnits.map((u) => u.key).filter((k) => hasSel(byKey.get(k)));
    const rest = keys.filter((k) => !hasSel(byKey.get(k)) || k === draggedKey);
    const at = rest.indexOf(draggedKey);
    const others = before.filter((k) => k !== draggedKey);
    // перед перетаскиваемым — те, что были перед ним; после — те, что были после
    const idx = before.indexOf(draggedKey);
    const head = before.slice(0, idx), tail = before.slice(idx + 1);
    rest.splice(at, 1, ...head, draggedKey, ...tail);
    void others;
    const same = rest.length === visibleUnits.length && rest.every((k, i) => k === visibleUnits[i].key);
    if (same) { renderList(); return; }
    visibleUnits = rest.map((k) => byKey.get(k)).filter(Boolean);
    await saveOrder(rest);
    renderList();
    tourNotify('dragged');
  }

  // Новый порядок видимых блоков занимает те же «места», что они занимали в полном списке,
  // поэтому скрытые фильтром блоки остаются на своих местах.
  async function saveOrder(visibleKeys) {
    const units = buildUnits(items).sort(compareManual);
    const byKey = new Map(units.map((u) => [u.key, u]));
    const visibleSet = new Set(visibleKeys);

    let vi = 0;
    const newKeys = units.map((u) => (visibleSet.has(u.key) ? visibleKeys[vi++] : u.key));
    if (newKeys.some((k) => !byKey.has(k))) {
      await loadItems(); // список на экране разошёлся с данными — перерисовываем
      return;
    }

    const changed = [];
    newKeys.forEach((key, index) => {
      const u = byKey.get(key);
      const members = u.type === 'group' ? u.items : [u.item];
      members.forEach((it) => {
        if (orderOf(it) !== index) {
          it.sort_order = index;
          changed.push({ ...it });
        }
      });
    });
    if (changed.length === 0) return;

    const { error } = await sb.from(TABLE).upsert(changed, { onConflict: 'id' });
    if (error) {
      console.error(error);
      alert(t('errOrder'));
      await loadItems();
    }
  }

  // Цена считается «автоматической», если она подтянута со ссылки и после этого не менялась
  function autoFields(price, link) {
    const isAuto = autoPrice !== null && price === autoPrice && link === autoLink;
    return { price_auto: isAuto, price_checked_at: isAuto ? new Date().toISOString() : null };
  }

  // ===== Создание / редактирование записи =====
  addForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    submitBtn.disabled = true;
    submitBtn.textContent = editingId ? t('saving') : t('adding');

    const wasEdit = !!editingId;
    try {
      const title = titleInput.value.trim();
      const price = Number(numberInput.value) || 0;
      const quantity = clampQty(quantityInput.value);
      const link = linkInput.value.trim();
      const groupName = groupInput.value.trim() || null;

      if (!title) {
        alert(t('errTitle'));
        return;
      }

      if (editingId) {
        let photoUrl = editingPhotoUrl;
        if (photoChanged) {
          const blob = await getCroppedBlob();
          if (blob) photoUrl = await uploadPhoto(blob, editingId);
        }
        const payload = { title, price, quantity, link, photo_url: photoUrl, group_name: groupName, ...autoFields(price, link) };

        // Если запись переехала в уже существующую группу — встаёт на место этой группы
        const oldGroup = (editingItem?.group_name || '').trim() || null;
        if (groupName && groupName !== oldGroup) {
          const pos = groupPosition(groupName, editingId);
          if (pos !== null) payload.sort_order = pos;
        }

        const { error } = await sb
          .from(TABLE)
          .update(payload)
          .eq('id', editingId)
          .eq('user_id', userId);
        if (error) throw error;
      } else {
        const { data, error } = await sb
          .from(TABLE)
          .insert([{
            user_id: userId,
            title,
            price,
            quantity,
            link,
            photo_url: null,
            group_name: groupName,
            sort_order: sortOrderForNew(groupName),
            ...autoFields(price, link)
          }])
          .select();
        if (error) throw error;

        const newItem = data[0];
        if (photoChanged) {
          const blob = await getCroppedBlob();
          if (blob) {
            const photoUrl = await uploadPhoto(blob, newItem.id);
            await sb.from(TABLE).update({ photo_url: photoUrl }).eq('id', newItem.id);
          }
        }
      }

      closeModal();
      await loadItems();
      tourNotify(wasEdit ? 'saved' : 'created');
    } catch (err) {
      console.error(err);
      alert(t('errGeneric'));
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = editingId ? t('save') : t('add');
    }
  });

  // Пример записи для обучения: создаётся, если человек пропустил создание своей и список пуст
  async function createSampleRecord() {
    const { error } = await sb.from(TABLE).insert([{
      user_id: userId,
      title: t('sampleTitle'),
      price: 0,
      quantity: 1,
      link: '',
      photo_url: null,
      group_name: null,
      sort_order: sortOrderForNew(null),
      price_auto: false,
      price_checked_at: null
    }]);
    if (error) { console.error(error); return; }
    await loadItems();
  }

  // ===== Удаление записи =====
  async function deleteItem(id) {
    if (viewerMode || shareMode || tourActive) return;
    if (!confirm(t('confirmDelete'))) return;
    const { error } = await sb.from(TABLE).delete().eq('id', id).eq('user_id', userId);
    if (error) {
      console.error(error);
      alert(t('errDelete'));
      return;
    }
    await loadItems();
  }

  // ===== Панель фильтров =====
  const filterBtn = document.getElementById('filterBtn');
  const filterPanel = document.getElementById('filterPanel');

  filterBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    filterPanel.classList.toggle('hidden');
    if (!filterPanel.classList.contains('hidden')) tourNotify('filters-open');
  });

  document.addEventListener('click', (e) => {
    if (tourActive) return; // во время обучения панель открывает и закрывает само обучение
    if (!filterPanel.contains(e.target) && e.target !== filterBtn) {
      filterPanel.classList.add('hidden');
    }
  });

  // ===== Настройки пользователя (язык, «больше не показывать») =====
  // Хранятся в Supabase (чтобы бот мог их сбросить командой /reset_setting) и дублируются в localStorage.
  async function loadSettings() {
    try {
      let r = await sb.from(SETTINGS_TABLE).select('lang, hide_tour, seen_guide').eq('user_id', userId).maybeSingle();
      let hasGuideCol = !r.error;
      if (r.error) r = await sb.from(SETTINGS_TABLE).select('lang, hide_tour').eq('user_id', userId).maybeSingle();   // колонки ещё нет
      if (r.error) throw r.error;
      const data = r.data;
      // база достижима — она главная (в том числе когда настройки сброшены ботом)
      settings = {
        lang: window.I18N?.[data?.lang] ? data.lang : null,
        hide_tour: !!data?.hide_tour,
        seen_guide: hasGuideCol ? (Number(data?.seen_guide) || 0) : settings.seen_guide
      };
      lsSet(LS_LANG, settings.lang);
      lsSet(LS_HIDE_TOUR, settings.hide_tour ? '1' : null);
      lsSet(LS_SEEN_GUIDE, String(settings.seen_guide));
    } catch (e) {
      // базы нет (например, не создана таблица) — живём на том, что запомнил браузер
      console.warn('settings: using local copy', e);
    }
    lang = settings.lang || 'en';
    applyLang();
  }

  async function saveSettings(patch) {
    Object.assign(settings, patch);
    lsSet(LS_LANG, settings.lang);
    lsSet(LS_HIDE_TOUR, settings.hide_tour ? '1' : null);
    lsSet(LS_SEEN_GUIDE, String(settings.seen_guide || 0));
    try {
      const row = {
        user_id: userId,
        lang: settings.lang,
        hide_tour: settings.hide_tour,
        updated_at: new Date().toISOString()
      };
      let { error } = await sb.from(SETTINGS_TABLE).upsert({ ...row, seen_guide: settings.seen_guide || 0 }, { onConflict: 'user_id' });
      if (error) ({ error } = await sb.from(SETTINGS_TABLE).upsert(row, { onConflict: 'user_id' }));   // колонки seen_guide ещё нет
      if (error) throw error;
    } catch (e) {
      console.warn('settings: not saved to the database', e);
    }
  }

  // ===== Окна выбора языка и приглашения на обучение =====
  const langOverlay = document.getElementById('langOverlay');
  const offerOverlay = document.getElementById('offerOverlay');
  const offerHide = document.getElementById('offerHide');

  function askLanguage() {
    return new Promise((resolve) => {
      langOverlay.classList.remove('hidden');
      const onClick = (e) => {
        const btn = e.target.closest('[data-lang]');
        if (!btn) return;
        langOverlay.removeEventListener('click', onClick);
        langOverlay.classList.add('hidden');
        resolve(btn.dataset.lang);
      };
      langOverlay.addEventListener('click', onClick);
    });
  }

  // Окно «Вышло обновление»: 'tour' — человек хочет пройти обучение, 'close' — закрыл
  function askUpdate() {
    return new Promise((resolve) => {
      const link = document.getElementById('updateLink');
      const url = window.updatesUrl || '';
      link.href = url || '#';
      link.classList.toggle('hidden', !url);
      const onLink = (e) => {
        if (tg?.openLink && url) { e.preventDefault(); tg.openLink(url); }   // в Telegram — во встроенном браузере
      };
      const updateOverlay = document.getElementById('updateOverlay');
      const tourBtn = document.getElementById('updateTour');
      const closeBtn = document.getElementById('updateClose');
      const finish = (answer) => {
        updateOverlay.classList.add('hidden');
        link.removeEventListener('click', onLink);
        tourBtn.removeEventListener('click', onTour);
        closeBtn.removeEventListener('click', onClose);
        resolve(answer);
      };
      const onTour = () => finish('tour');
      const onClose = () => finish('close');
      link.addEventListener('click', onLink);
      tourBtn.addEventListener('click', onTour);
      closeBtn.addEventListener('click', onClose);
      updateOverlay.classList.remove('hidden');
    });
  }

  function askTour() {
    return new Promise((resolve) => {
      offerHide.checked = false;
      offerOverlay.classList.remove('hidden');
      const finish = async (accepted) => {
        offerOverlay.classList.add('hidden');
        offerYes.removeEventListener('click', yes);
        offerNo.removeEventListener('click', no);
        if (offerHide.checked) await saveSettings({ hide_tour: true });
        resolve(accepted);
      };
      const yes = () => finish(true);
      const no = () => finish(false);
      const offerYes = document.getElementById('offerYes');
      const offerNo = document.getElementById('offerNo');
      offerYes.addEventListener('click', yes);
      offerNo.addEventListener('click', no);
    });
  }

  // ===== Интерактивное обучение =====
  // Человек сам нажимает то, что подсвечено: подсвеченное место «пропускает» нажатия, всё остальное закрыто.
  // Шаги бывают двух видов:
  //   waitFor — ждём действия (нажал «+», удержал «+», создал запись...), кнопки «Далі» нет;
  //   next    — справочный шаг (поля формы, нижняя панель...): есть кнопка «Далі».
  // Через TOUR_STEP_MS подсказка пропадает: справочный шаг сам переходит дальше, а шаг с действием
  // просто прячет подсказку (подсвеченное место остаётся; тап по затемнению показывает её снова).
  // «Пропустить» есть там, где можно отказаться от действия. Крестик закрывает обучение целиком.
  const TOUR_STEP_MS = 10000;
  const tourShield = document.getElementById('tourShield');
  const tourSpots = [document.getElementById('tourSpot'), document.getElementById('tourSpot2')];
  const tourTip = document.getElementById('tourTip');
  const tourText = document.getElementById('tourText');
  const tourCount = document.getElementById('tourCount');
  const tourNextBtn = document.getElementById('tourNext');
  const tourSkipBtn = document.getElementById('tourSkip');
  const tourCloseBtn = document.getElementById('tourClose');
  const tourTimerBar = document.getElementById('tourTimerBar');
  const filterPanelEl = document.getElementById('filterPanel');

  // sel — что подсвечиваем (строка или массив); holeBottom — насколько ниже можно нажимать (выпадающий список группы);
  // skip — что делает «Пропустить»; panel — панель фильтров открыта на этом шаге
  const TOUR_STEPS = [
    { key: 'tourPlus', sel: '.ostrov', waitFor: 'create-open' },
    { key: 'tourPhoto', sel: '#dropZone', next: true },
    { key: 'tourLink', sel: '#linkInput', next: true },
    { key: 'tourTitle', sel: '#titleInput', next: true },
    { key: 'tourPrice', sel: '#numberInput', next: true },
    { key: 'tourQuantity', sel: '#quantityInput', next: true },
    { key: 'tourGroup', sel: '#groupInput', holeBottom: 200, next: true },
    { key: 'tourSubmit', sel: '#submitBtn', waitFor: 'created', skip: 'createSample' },
    // tourOpen (открытие ссылки записи) в обучении не используется
    { key: 'tourEdit', sel: '.ostrov', waitFor: 'edit-on' },
    { key: 'tourEditTap', sel: '.list .block_r', waitFor: 'edit-open' },
    { key: 'tourEditSave', sel: '#submitBtn', waitFor: 'saved', skip: 'closeEdit' },
    { key: 'tourEditExit', sel: '.ostrov', waitFor: 'edit-off' },
    { key: 'tourDrag', sel: '.list', waitFor: 'dragged', next: true },
    { key: 'tourFooter', sel: '.fo', next: true },
    { key: 'tourFiltersTap', sel: '#filterBtn', waitFor: 'filters-open' },
    { key: 'tourFilters', sel: '#filterPanel', panel: true, next: true },
    { key: 'tourShare', sel: '#sharebtn', waitFor: 'share-on' },
    { key: 'tourShareDo', sel: ['#shareBar', '.list'], waitFor: 'share-done', skip: 'cancelShare' },
    { key: 'tourEnd', sel: null, next: true, last: true }
  ];

  let tourActive = false;
  let tourIndex = 0;
  let tourTimer = null;
  let tourAdvancing = false;
  let tourTick = null;

  function tourEls(step) {
    return [].concat(step.sel || []).map((q) => document.querySelector(q)).filter(Boolean);
  }

  function tourRect(el, extraBottom = 0) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) return null;
    return { left: r.left, top: r.top, right: r.right, bottom: r.bottom + extraBottom };
  }

  // Подсвеченные места рисуем рамкой и «вырезаем» в перехватчике нажатий, чтобы в них можно было нажимать
  function placeTour(scroll) {
    if (!tourActive) return;
    const step = TOUR_STEPS[tourIndex];
    const els = tourEls(step);
    if (scroll && els[0]) els[0].scrollIntoView({ block: 'nearest', inline: 'nearest' });

    const pad = 6;
    const holes = [];
    tourSpots.forEach((spot, i) => {
      const r = els[i] ? tourRect(els[i]) : null;
      if (!r) { spot.classList.add('hidden'); return; }
      spot.classList.remove('hidden');
      spot.style.left = (r.left - pad) + 'px';
      spot.style.top = (r.top - pad) + 'px';
      spot.style.width = (r.right - r.left + pad * 2) + 'px';
      spot.style.height = (r.bottom - r.top + pad * 2) + 'px';
      const h = tourRect(els[i], step.holeBottom || 0);
      holes.push({ l: h.left - pad, t: h.top - pad, r: h.right + pad, b: h.bottom + pad });
    });

    const path = ['0 0', '100% 0', '100% 100%', '0 100%', '0 0'];
    holes.forEach((h) => {
      path.push(`${h.l}px ${h.t}px`, `${h.l}px ${h.b}px`, `${h.r}px ${h.b}px`, `${h.r}px ${h.t}px`, `${h.l}px ${h.t}px`, '0 0');
    });
    tourShield.style.clipPath = holes.length ? `polygon(evenodd, ${path.join(', ')})` : 'none';

    // Подсказка сверху; если подсвеченное место в верхней части экрана — переносим вниз, чтобы не закрывать его
    const first = els[0] ? tourRect(els[0]) : null;
    const tipH = tourTip.offsetHeight || 120;
    tourTip.classList.toggle('bottom', !!first && first.top < tipH + 30);
  }

  function startTourTimer(i, auto) {
    clearTimeout(tourTimer);
    tourTip.classList.remove('no-timer');
    tourTimerBar.style.animation = 'none';
    void tourTimerBar.offsetWidth;
    tourTimerBar.style.animation = `tour-timer ${TOUR_STEP_MS}ms linear forwards`;
    tourTimer = setTimeout(() => {
      if (!tourActive || tourIndex !== i) return;
      if (auto) showTourStep(i + 1);
      else tourTip.classList.add('faded');
    }, TOUR_STEP_MS);
  }

  function showTourStep(i) {
    clearTimeout(tourTimer);
    tourAdvancing = false;
    if (i >= TOUR_STEPS.length) { endTour(); return; }
    tourIndex = i;
    const step = TOUR_STEPS[i];

    // уже в нужном состоянии (например, режим редактирования включили раньше) — идём дальше
    if ((step.waitFor === 'edit-on' && editMode) || (step.waitFor === 'edit-off' && !editMode)) {
      showTourStep(i + 1);
      return;
    }

    closeGroupPicker();
    filterPanelEl.classList.toggle('hidden', !step.panel);
    // шаги «удержите +»: если окно создания осталось открытым, закрываем — оно закрывает «+» и подсказку
    if ((step.waitFor === 'edit-on' || step.waitFor === 'edit-off') && !modalOverlay.classList.contains('hidden')) closeModal();

    // если подсвечивать нечего (например, список скрыт фильтром), шаг становится справочным
    const missing = !!step.sel && tourEls(step).length === 0;
    const info = !!step.next || missing;

    tourText.textContent = t(step.key);
    tourCount.textContent = `${i + 1}/${TOUR_STEPS.length}`;
    tourNextBtn.textContent = step.last ? t('tourDone') : t('tourNext');
    tourNextBtn.classList.toggle('hidden', !info);
    tourSkipBtn.textContent = t('tourSkip');
    tourSkipBtn.classList.toggle('hidden', !step.skip);
    tourTip.classList.remove('hidden', 'faded');

    startTourTimer(i, info);
    requestAnimationFrame(() => requestAnimationFrame(() => placeTour(true)));
  }

  // Приложение сообщает обучению о действиях человека
  function tourNotify(name) {
    if (!tourActive || tourAdvancing) return;
    const step = TOUR_STEPS[tourIndex];
    if (step.waitFor !== name) return;
    tourAdvancing = true;
    clearTimeout(tourTimer);
    const idx = tourIndex;
    setTimeout(() => { if (tourActive && tourIndex === idx) showTourStep(idx + 1); }, 350);
  }

  function startTour() {
    if (tourActive || viewerMode) return;
    if (editMode) { editMode = false; document.body.classList.remove('edit-mode'); }
    if (shareMode) exitShareMode();
    tourActive = true;
    tourShield.classList.remove('hidden');
    tourTick = setInterval(() => placeTour(false), 300); // следим за изменением размеров (окно, список, выпадающий список)
    showTourStep(0);
  }

  function endTour() {
    clearTimeout(tourTimer);
    clearInterval(tourTick);
    tourActive = false;
    tourShield.classList.add('hidden');
    tourShield.style.clipPath = 'none';
    tourSpots.forEach((sp) => sp.classList.add('hidden'));
    tourTip.classList.add('hidden');
    filterPanelEl.classList.add('hidden');
    closeGroupPicker();
    if (!modalOverlay.classList.contains('hidden')) closeModal();
    if (editMode) { editMode = false; document.body.classList.remove('edit-mode'); }
    if (shareMode) exitShareMode();
  }

  tourNextBtn.addEventListener('click', () => showTourStep(tourIndex + 1));
  tourCloseBtn.addEventListener('click', endTour);
  tourSkipBtn.addEventListener('click', async () => {
    const step = TOUR_STEPS[tourIndex];
    const idx = tourIndex;
    if (step.skip === 'createSample') {
      closeModal();
      if (items.length === 0) await createSampleRecord(); // чтобы дальше было что редактировать и перетаскивать
    } else if (step.skip === 'closeEdit') {
      closeModal();
    } else if (step.skip === 'cancelShare') {
      exitShareMode();
    }
    if (tourActive && tourIndex === idx) showTourStep(idx + 1);
  });

  // тап по затемнению возвращает спрятанную подсказку
  tourShield.addEventListener('click', () => {
    if (!tourTip.classList.contains('faded')) return;
    tourTip.classList.remove('faded');
    startTourTimer(tourIndex, false);
  });

  // пока человек сам пользуется подсвеченным местом справочного шага, автопереход не срабатывает
  function pauseTourTimer(e) {
    if (!tourActive) return;
    const step = TOUR_STEPS[tourIndex];
    if (!step.next) return;
    if (tourEls(step).some((el) => el.contains(e.target))) {
      clearTimeout(tourTimer);
      tourTip.classList.add('no-timer');
    }
  }
  document.addEventListener('pointerdown', pauseTourTimer, true);
  document.addEventListener('keydown', pauseTourTimer, true);

  window.addEventListener('resize', () => placeTour(false));
  modalOverlay.addEventListener('scroll', () => placeTour(false), true);

  // ===== Старт =====
  async function startList() {
    const token = getStartParam();
    if (token) {
      const ok = await loadShared(token);
      if (ok) return;
      showToast(t('sharedNotFound'));
    }
    await loadItems({ checkPrices: true });
  }

  async function onboarding(listReady) {
    const isNewUser = !settings.lang;
    if (isNewUser) {
      const chosen = await askLanguage();
      lang = chosen;
      await saveSettings({ lang: chosen, seen_guide: GUIDE_VERSION });   // новичку «что нового» не нужно — он и так знакомится
      applyLang();
    }
    await listReady;               // нужно знать, не чужой ли это список
    if (viewerMode) return;
    // Вышло обновление, требующее гайда (поднята guideVersion в version.js): один раз вместо приглашения на обучение
    if (!isNewUser && GUIDE_VERSION && (settings.seen_guide || 0) < GUIDE_VERSION) {
      const answer = await askUpdate();
      await saveSettings({ seen_guide: GUIDE_VERSION });
      if (answer === 'tour') startTour();
      return;
    }
    if (settings.hide_tour) return;
    const accepted = await askTour();
    if (accepted) startTour();
  }

  applyLang();                     // сразу показываем сохранённый язык, без мигания
  initSortable();
  const settingsReady = loadSettings();
  const listReady = startList();
  settingsReady.then(() => onboarding(listReady));
});