// ============================================================
// ADMIN KARYAWAN: MANAJEMEN STAFF, MODAL EDIT & PREVIEW
// ============================================================

let currentDeptFilter = 'all';

// --- FILTER STAFF ---
function setDeptFilter(btn, deptName) {
    document.querySelectorAll('.dept-chip').forEach(c => {
        c.className = "dept-chip whitespace-nowrap px-5 py-2 rounded-full text-[10px] font-bold border border-slate-200 bg-white text-slate-500 hover:border-blue-200 hover:text-blue-600 transition-all";
    });

    btn.className = "dept-chip active whitespace-nowrap px-5 py-2 rounded-full text-[10px] font-bold border transition-all bg-blue-600 text-white border-blue-600 shadow-md shadow-blue-500/20";
    currentDeptFilter = deptName;
    filterStaff();
}

function filterStaff() {
    let input = document.getElementById('searchStaff').value.toLowerCase();
    let items = document.getElementsByClassName('staff-item');
    let hasResult = false;

    for (let i = 0; i < items.length; i++) {
        let item = items[i];
        let name = item.getElementsByClassName('staff-name')[0].innerText.toLowerCase();
        let dept = item.getAttribute('data-dept');

        let matchName = name.includes(input);
        let matchDept = (currentDeptFilter === 'all') || (dept === currentDeptFilter);

        if (matchName && matchDept) {
            item.style.display = "";
            hasResult = true;
        } else {
            item.style.display = "none";
        }
    }

    const noResult = document.getElementById('noResult');
    if (noResult) noResult.classList.toggle('hidden', hasResult);
}

// --- FILTER ATASAN (HIERARKI) ---
function filterAtasan(selectedRole, targetSelectId = 'supervisorSelect') {
    const select = document.getElementById(targetSelectId);
    if (!select) return;

    let defaultText = "";
    if (selectedRole === 'employee') {
        defaultText = "Auto: Cari SPV/Manager Dept Ini";
    } else if (selectedRole === 'supervisor') {
        defaultText = "Auto: Cari Manager Dept Ini";
    } else if (selectedRole === 'manager') {
        defaultText = "Auto: Cari Director";
    } else if (selectedRole === 'director') {
        defaultText = "Auto: Langsung ke HRD/Admin";
    } else {
        defaultText = "-- Default (Auto ke HRD) --";
    }

    select.innerHTML = `<option value="">${defaultText}</option>`;

    let targetRole = [];
    if (selectedRole === 'employee') targetRole = ['supervisor', 'manager'];
    else if (selectedRole === 'supervisor') targetRole = ['manager', 'director'];
    else if (selectedRole === 'manager') targetRole = ['director'];

    if (typeof allSuperiors !== 'undefined') {
        const candidates = allSuperiors.filter(u => targetRole.includes(u.role));
        candidates.forEach(u => {
            const opt = document.createElement('option');
            opt.value = u.id;
            opt.innerText = `${u.name} (${u.role.toUpperCase()} - ${u.dept})`;
            select.appendChild(opt);
        });
    }
}

// --- MODAL ADD USER LOGIC ---
function switchModalTab(tabIndex) {
    const tab1 = document.getElementById('tabContent1');
    const tab2 = document.getElementById('tabContent2');
    const btn1 = document.getElementById('tabBtn1');
    const btn2 = document.getElementById('tabBtn2');
    const btnNext = document.getElementById('btnNext');
    const btnSubmit = document.getElementById('btnSubmit');

    if (!tab1 || !tab2) return;

    if (tabIndex === 1) {
        tab1.classList.remove('hidden');
        tab2.classList.add('hidden');
        btn1.className = "flex-1 py-2.5 text-xs font-bold text-blue-600 bg-slate-50 rounded-t-lg transition-all flex items-center justify-center gap-2 border-b-2 border-blue-600";
        btn2.className = "flex-1 py-2.5 text-xs font-bold text-blue-200 hover:bg-blue-700/50 rounded-t-lg transition-all flex items-center justify-center gap-2 border-b-2 border-transparent";
        btnNext.classList.remove('hidden');
        btnSubmit.classList.remove('flex');
        btnSubmit.classList.add('hidden');
    } else {
        tab1.classList.add('hidden');
        tab2.classList.remove('hidden');
        btn1.className = "flex-1 py-2.5 text-xs font-bold text-blue-200 hover:bg-blue-700/50 rounded-t-lg transition-all flex items-center justify-center gap-2 border-b-2 border-transparent";
        btn2.className = "flex-1 py-2.5 text-xs font-bold text-blue-600 bg-slate-50 rounded-t-lg transition-all flex items-center justify-center gap-2 border-b-2 border-blue-600";
        btnNext.classList.add('hidden');
        btnSubmit.classList.remove('hidden');
        btnSubmit.classList.add('flex');
    }
}

function tutupModalUser() {
    const modal = document.getElementById('modalAddUser');
    if (modal) {
        modal.classList.add('hidden');
        setTimeout(() => switchModalTab(1), 300);
        updateRadiusToggleUI('add', true);
    }
}

function previewPhoto(input) {
    const preview = document.getElementById('imgPreview');
    const placeholder = document.getElementById('uploadPlaceholder');
    if (input.files && input.files[0]) {
        const reader = new FileReader();
        reader.onload = function(e) {
            if (preview) {
                preview.src = e.target.result;
                preview.classList.remove('hidden');
            }
            if (placeholder) placeholder.classList.add('hidden');
        };
        reader.readAsDataURL(input.files[0]);
    }
}

function previewEditPhoto(input) {
    if (input.files && input.files[0]) {
        var reader = new FileReader();
        reader.onload = function(e) {
            document.getElementById('edit_imgPreview').src = e.target.result;
        };
        reader.readAsDataURL(input.files[0]);
    }
}

function autoUsername() {
    const namaInput = document.querySelector('#formAddUser input[name="full_name"]');
    if (namaInput && namaInput.value.trim().length > 2) {
        let cleanName = namaInput.value.trim().split(' ')[0].toLowerCase().replace(/[^a-z0-9]/g, '');
        let randomSuffix = Math.floor(100 + Math.random() * 900);
        const usernameInput = document.querySelector('#formAddUser input[name="username"]');
        if (usernameInput) usernameInput.value = `${cleanName}${randomSuffix}`;
    } else {
        Swal.fire({
            icon: 'warning', text: 'Isi Nama Lengkap minimal 3 huruf dulu!', toast: true, position: 'top-end', showConfirmButton: false, timer: 3000
        });
    }
}

function genPassword() {
    const chars = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#";
    let pass = "";
    for (let i = 0; i < 8; i++) pass += chars.charAt(Math.floor(Math.random() * chars.length));
    const inputPass = document.getElementById('inputPassword');
    if (inputPass) {
        inputPass.value = pass;
        inputPass.type = "text";
    }
}

// --- PILIHAN JADWAL KERJA (STANDAR & TEMPLATE CUSTOM) ---
function handleScheduleSelect(selectEl, mode) {
    if (!selectEl) return;
    const opt = selectEl.options[selectEl.selectedIndex];
    const schedId = opt?.dataset?.scheduleId || "";
    const summary = opt?.dataset?.summary || "";
    const hiddenInput = document.getElementById(`${mode}_schedule_id`);
    const infoBox = document.getElementById(`${mode}_schedule_template_info`);
    const regularBox = document.getElementById(`${mode}_shift_regular`);
    const sabtuBox = document.getElementById(`${mode}_shift_sabtu`);
    const dinamisBox = document.getElementById(`${mode}_shift_dinamis_info`);

    if (hiddenInput) hiddenInput.value = schedId;

    if (schedId) {
        if (regularBox) regularBox.classList.add('hidden');
        if (sabtuBox) sabtuBox.classList.add('hidden');
        if (dinamisBox) dinamisBox.classList.add('hidden');
        if (infoBox) {
            infoBox.innerHTML = `<strong>Rincian Template Custom:</strong><br>${summary}`;
            infoBox.classList.remove('hidden');
        }
    } else {
        if (infoBox) infoBox.classList.add('hidden');
        toggleShiftInputs(selectEl.value, mode);
    }
}

// --- MODAL EDIT USER LOGIC ---
function openEditModal(user) {
    document.getElementById('edit_user_id').value = user.id;
    document.getElementById('edit_full_name').value = user.full_name;
    document.getElementById('edit_email').value = user.email || '';
    document.getElementById('edit_nik_perusahaan').value = user.nik_perusahaan || '';
    document.getElementById('edit_position').value = user.position;

    let statusVal = user.status_karyawan;
    if (statusVal === 'Permanen') statusVal = 'Tetap';
    document.getElementById('edit_status_karyawan').value = statusVal;

    document.getElementById('edit_leave_balance').value = user.leave_balance;
    document.getElementById('edit_branch_id').value = user.branch_id || 1;
    document.getElementById('edit_correction_quota').value = user.correction_quota !== undefined ? user.correction_quota : 3;
    document.getElementById('edit_tanggal_lahir').value = user.tanggal_lahir;

    const viewInputEdit = document.getElementById('view_tanggal_lahir_edit');
    if (viewInputEdit) {
        if (user.tanggal_lahir && user.tanggal_lahir.includes('-')) {
            const [year, month, day] = user.tanggal_lahir.split('-');
            viewInputEdit.value = `${day}-${month}-${year}`;
        } else {
            viewInputEdit.value = (user.tanggal_lahir && user.tanggal_lahir !== 'None') ? user.tanggal_lahir : '';
        }
    }

    const elBpjsKes = document.getElementById('edit_bpjs_kes');
    const elBpjsTk = document.getElementById('edit_bpjs_tk');
    if (elBpjsKes) elBpjsKes.value = (user.bpjs_kes && user.bpjs_kes !== 'None') ? user.bpjs_kes : '';
    if (elBpjsTk) elBpjsTk.value = (user.bpjs_tk && user.bpjs_tk !== 'None') ? user.bpjs_tk : '';

    document.getElementById('edit_shift_start').value = user.shift_start || "08:00";
    document.getElementById('edit_shift_end').value = user.shift_end || "17:00";
    document.getElementById('edit_shift_start_sabtu').value = (user.shift_start_sabtu && user.shift_start_sabtu !== 'None') ? user.shift_start_sabtu : "08:00";
    document.getElementById('edit_shift_end_sabtu').value = (user.shift_end_sabtu && user.shift_end_sabtu !== 'None') ? user.shift_end_sabtu : "13:00";

    const editWorkDaysEl = document.getElementById('edit_work_days');
    if (editWorkDaysEl) {
        if (user.schedule_id && user.schedule_id !== 'None' && user.schedule_id !== '') {
            const matchOpt = Array.from(editWorkDaysEl.options).find(o => o.dataset.scheduleId == user.schedule_id);
            if (matchOpt) {
                matchOpt.selected = true;
            } else {
                editWorkDaysEl.value = user.work_days || "Senin - Jumat";
            }
        } else {
            editWorkDaysEl.value = user.work_days || "Senin - Jumat";
        }
        handleScheduleSelect(editWorkDaysEl, 'edit');
    }

    let rVal = user.use_radius;
    if (rVal === undefined || rVal === 'None' || rVal === null || rVal === '') rVal = 1;
    updateRadiusToggleUI('edit', (rVal == 1 || rVal === '1'));

    const tglJoin = user.join_date && user.join_date !== 'None' ? user.join_date : '2020-01-01';
    document.getElementById('edit_join_date').value = tglJoin;

    document.querySelectorAll('input[name="role"][id^="edit_role_"]').forEach(el => el.checked = false);
    const roleRadio = document.getElementById(`edit_role_${user.role}`);
    if (roleRadio) {
        roleRadio.checked = true;
        filterAtasan(user.role, 'edit_supervisorSelect');
    }

    document.querySelectorAll('.edit-dept-checkbox').forEach(box => box.checked = false);
    if (user.department) {
        user.department.split(',').forEach(deptName => {
            const checkbox = document.getElementById(`edit_dept_${deptName.trim()}`);
            if (checkbox) checkbox.checked = true;
        });
    }

    document.getElementById('edit_akses_scope').value = user.akses_scope || 'departemen';
    toggleCustomDeptX(user.akses_scope || 'departemen', 'edit');

    document.querySelectorAll('.edit-custom-dept-checkbox').forEach(box => box.checked = false);
    if (user.akses_custom_dept && user.akses_custom_dept !== 'None') {
        user.akses_custom_dept.split(',').forEach(dept => {
            const checkbox = document.getElementById(`edit_akses_custom_dept_${dept.trim()}`);
            if (checkbox) checkbox.checked = true;
        });
    }

    document.querySelectorAll('.edit-akses-checkbox').forEach(box => box.checked = false);
    if (user.akses_modul && user.akses_modul !== 'None') {
        user.akses_modul.split(',').forEach(mod => {
            const checkbox = document.getElementById(`edit_akses_${mod.trim()}`);
            if (checkbox) checkbox.checked = true;
        });
    }

    setTimeout(() => {
        const spvSelect = document.getElementById('edit_supervisorSelect');
        if (spvSelect) spvSelect.value = (user.supervisor_id && user.supervisor_id !== 'None') ? user.supervisor_id : "";
    }, 100);

    const imgEl = document.getElementById('edit_imgPreview');
    if (user.profile_pic && user.profile_pic !== 'None') {
        imgEl.src = `/uploads/${user.profile_pic}`;
    } else {
        imgEl.src = `https://ui-avatars.com/api/?name=${encodeURIComponent(user.full_name)}&background=random&size=200`;
    }

    const btnDel = document.getElementById('btnDeleteUser');
    if (btnDel) {
        btnDel.onclick = function() { konfirmasiHapus(user.id, user.full_name); };
    }

    document.getElementById('modalEditUser').classList.remove('hidden');
}

// --- SUBMIT USER FORMS ---
const formAddUser = document.getElementById('formAddUser');
if (formAddUser) {
    formAddUser.addEventListener('submit', function(e) {
        e.preventDefault();
        const fd = new FormData(this);
        fetch('/admin/add_user', { method: 'POST', body: fd })
            .then(r => r.json())
            .then(d => {
                if (d.status === 'success') Swal.fire('Sukses', d.pesan, 'success').then(() => location.reload());
                else Swal.fire('Gagal', d.pesan, 'error');
            });
    });
}

function submitEditUser(event) {
    event.preventDefault();
    const form = document.getElementById('formEditUser');
    const formData = new FormData(form);
    const btnSimpan = form.querySelector('button[type="submit"]');

    const originalText = btnSimpan.innerHTML;
    btnSimpan.innerHTML = 'Menyimpan...';
    btnSimpan.disabled = true;

    fetch('/admin/edit_user', { method: 'POST', body: formData })
        .then(r => r.json())
        .then(data => {
            if (data.status === 'success') {
                Swal.fire({ icon: 'success', title: 'Berhasil!', text: data.pesan, timer: 1500, showConfirmButton: false })
                    .then(() => location.reload());
                closeModal('modalEditUser');
            } else {
                Swal.fire('Gagal', data.pesan, 'error');
                btnSimpan.innerHTML = originalText;
                btnSimpan.disabled = false;
            }
        })
        .catch(() => {
            Swal.fire('Error', 'Terjadi kesalahan server', 'error');
            btnSimpan.innerHTML = originalText;
            btnSimpan.disabled = false;
        });
}

// --- HAPUS USER ---
function konfirmasiHapus(userId, userName) {
    Swal.fire({
        title: 'Hapus Karyawan?',
        text: `Anda akan menghapus "${userName}". Data akan diarsipkan (nonaktif) dan username dibebaskan.`,
        icon: 'warning',
        showCancelButton: true,
        confirmButtonColor: '#e11d48',
        cancelButtonColor: '#64748b',
        confirmButtonText: 'Ya, Hapus!',
        cancelButtonText: 'Batal',
        reverseButtons: true
    }).then((result) => {
        if (result.isConfirmed) {
            let formData = new FormData();
            formData.append('user_id', userId);

            fetch('/admin/delete_user', { method: 'POST', body: formData })
                .then(r => r.json())
                .then(data => {
                    if (data.status === 'success') Swal.fire('Terhapus!', data.pesan, 'success').then(() => location.reload());
                    else Swal.fire('Gagal', data.pesan, 'error');
                })
                .catch(() => Swal.fire('Error', 'Terjadi kesalahan server', 'error'));
        }
    });
}

// --- PREVIEW PROFILE KARYAWAN ---
function openPreviewUser(user) {
    const imgEl = document.getElementById('preview_foto');
    if (imgEl) {
        if (user.profile_pic && user.profile_pic !== 'None') {
            imgEl.src = `/uploads/${user.profile_pic}`;
        } else {
            imgEl.src = `https://ui-avatars.com/api/?name=${encodeURIComponent(user.full_name)}&background=f1f5f9&color=475569&size=200&font-size=0.4`;
        }
    }

    setText('preview_nama', user.full_name);
    setText('preview_role', (user.role || '-').toUpperCase());
    setText('preview_nik', user.employee_id || '-');
    setText('preview_nik_perusahaan', user.nik_perusahaan || '-');
    setText('preview_username', user.username || '-');
    setText('preview_email', user.email || '-');

    const pos = user.position || '-';
    const dept = user.department || '-';
    const branch = user.branch_name || 'Kantor Pusat';
    setText('preview_jabatan_dept', `${pos} • ${dept} • ${branch}`);

    setText('preview_cuti', `${user.leave_balance || 0} Hari`);
    setText('preview_koreksi', `${user.correction_quota !== undefined && user.correction_quota !== 'None' ? user.correction_quota : 0} Kali`);
    setText('preview_bpjs_kes', user.bpjs_kes && user.bpjs_kes !== 'None' ? user.bpjs_kes : '-');
    setText('preview_bpjs_tk', user.bpjs_tk && user.bpjs_tk !== 'None' ? user.bpjs_tk : '-');
    setText('preview_atasan', user.supervisor_name || '-');
    setText('preview_join_date', user.join_date || '-');
    setText('preview_hari_kerja', user.work_days || 'Senin - Jumat');

    if (user.schedule_id && user.schedule_id !== 'None' && user.schedule_id !== '') {
        setText('preview_jam_masuk', 'Sesuai Template');
        setText('preview_jam_pulang', 'Sesuai Template');
    } else if (user.work_days && user.work_days.includes('Dinamis')) {
        setText('preview_jam_masuk', 'Bebas');
        setText('preview_jam_pulang', 'Bebas');
    } else {
        setText('preview_jam_masuk', user.shift_start || '08:00');
        setText('preview_jam_pulang', user.shift_end || '17:00');
    }

    const statusText = user.status_karyawan || 'Kontrak';
    const badgeEl = document.getElementById('preview_status_badge');
    badgeEl.className = 'absolute bottom-1 right-0 px-2 py-0.5 text-[10px] font-bold uppercase rounded-full border-2 border-white shadow-sm z-20';

    if (statusText === 'Tetap' || statusText === 'Permanen') {
        badgeEl.classList.add('bg-emerald-500', 'text-white');
        badgeEl.innerText = 'Tetap';
    } else if (statusText === 'Probation') {
        badgeEl.classList.add('bg-amber-400', 'text-white');
        badgeEl.innerText = 'Probation';
    } else if (statusText === 'Magang') {
        badgeEl.classList.add('bg-purple-500', 'text-white');
        badgeEl.innerText = 'Magang';
    } else {
        badgeEl.classList.add('bg-blue-500', 'text-white');
        badgeEl.innerText = 'Kontrak';
    }

    let rVal = user.use_radius;
    if (rVal === undefined || rVal === 'None' || rVal === null || rVal === '') rVal = 1;

    const isRadiusActive = (rVal == 1 || rVal === '1');
    const toggleBg = document.getElementById('preview_radius_toggle');
    const toggleKnob = document.getElementById('preview_radius_knob');
    const iconBox = document.getElementById('preview_radius_icon');
    const radiusText = document.getElementById('preview_radius_text');

    if (isRadiusActive) {
        if (toggleBg) toggleBg.style.backgroundColor = '#2563eb';
        if (toggleKnob) toggleKnob.style.transform = "translateX(16px)";
        if (iconBox) iconBox.className = "h-8 w-8 rounded-lg flex items-center justify-center shadow-sm border border-blue-100 bg-blue-50 text-blue-600";
        if (radiusText) radiusText.innerText = "Terkunci di Radius Kantor";
    } else {
        if (toggleBg) toggleBg.style.backgroundColor = '#e2e8f0';
        if (toggleKnob) toggleKnob.style.transform = "translateX(0px)";
        if (iconBox) iconBox.className = "h-8 w-8 rounded-lg flex items-center justify-center shadow-sm border border-slate-200 bg-slate-50 text-slate-400";
        if (radiusText) radiusText.innerText = "Absen Bebas Lokasi";
    }

    const btnEdit = document.getElementById('btn_quick_edit');
    if (btnEdit) {
        btnEdit.onclick = function() {
            closeModal('modalPreviewUser');
            setTimeout(() => { openEditModal(user); }, 200);
        };
    }

    document.getElementById('modalPreviewUser').classList.remove('hidden');
}

// --- HELPER MASKING & TOGGLES ---
function updateRadiusToggleUI(mode, isActive) {
    const container = document.getElementById(`switch${mode === 'add' ? 'Add' : 'Edit'}RadiusContainer`);
    const dot = document.getElementById(`switch${mode === 'add' ? 'Add' : 'Edit'}RadiusDot`);
    const hiddenInput = document.getElementById(`${mode}_use_radius`);

    if (!container || !dot || !hiddenInput) return;

    if (isActive) {
        container.style.backgroundColor = '#2563eb';
        dot.style.transform = 'translateX(16px)';
        hiddenInput.value = "1";
    } else {
        container.style.backgroundColor = '#e2e8f0';
        dot.style.transform = 'translateX(0px)';
        hiddenInput.value = "0";
    }
}

function klikToggleRadius(mode) {
    const hiddenInput = document.getElementById(`${mode}_use_radius`);
    if (!hiddenInput) return;
    const currentState = hiddenInput.value === "1";
    updateRadiusToggleUI(mode, !currentState);
}

function toggleShiftInputs(val, mode) {
    const regularBox = document.getElementById(mode + '_shift_regular');
    const sabtuBox = document.getElementById(mode + '_shift_sabtu');
    const dinamisBox = document.getElementById(mode + '_shift_dinamis_info');

    if (!regularBox) return;

    if (val.includes("Dinamis")) {
        regularBox.classList.add('hidden');
        sabtuBox.classList.add('hidden');
        dinamisBox.classList.remove('hidden');
    } else if (val === "Senin - Sabtu (Sabtu Beda Jam)") {
        regularBox.classList.remove('hidden');
        sabtuBox.classList.remove('hidden');
        dinamisBox.classList.add('hidden');
    } else {
        regularBox.classList.remove('hidden');
        sabtuBox.classList.add('hidden');
        dinamisBox.classList.add('hidden');
    }
}

function toggleCustomDeptX(val, mode) {
    const container = document.getElementById(mode + '_custom_dept_container');
    if (container) {
        if (val === 'custom') container.classList.remove('hidden');
        else container.classList.add('hidden');
    }
}

function handleDeptSelection(checkbox) {
    const selectedRole = document.querySelector('input[name="role"]:checked')?.value;
    if (selectedRole !== 'director' && checkbox.checked) {
        document.querySelectorAll('.dept-checkbox').forEach(box => {
            if (box !== checkbox) box.checked = false;
        });
    }
}

function formatInputTanggal(input, targetHiddenId) {
    let digits = input.value.replace(/\D/g, '');
    if (digits.length > 8) digits = digits.substring(0, 8);

    let formatted = '';
    if (digits.length > 0) formatted += digits.substring(0, 2);
    if (digits.length > 2) formatted += '-' + digits.substring(2, 4);
    if (digits.length > 4) formatted += '-' + digits.substring(4, 8);

    input.value = formatted;

    if (digits.length === 8) {
        const day = digits.substring(0, 2);
        const month = digits.substring(2, 4);
        const year = digits.substring(4, 8);
        document.getElementById(targetHiddenId).value = `${year}-${month}-${day}`;
    } else {
        document.getElementById(targetHiddenId).value = '';
    }
}

document.addEventListener("DOMContentLoaded", () => {
    filterAtasan('employee');
});