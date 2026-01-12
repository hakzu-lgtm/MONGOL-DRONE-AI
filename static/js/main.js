/**
 * Mongolia Drone AI Analysis - Web Frontend
 */

document.addEventListener('DOMContentLoaded', function() {
    // Elements
    const uploadForm = document.getElementById('uploadForm');
    const rgbVideoInput = document.getElementById('rgbVideo');
    const thermalVideoInput = document.getElementById('thermalVideo');
    const thermalCameraSelect = document.getElementById('thermalCamera');
    const rgbFileName = document.getElementById('rgbFileName');
    const thermalFileName = document.getElementById('thermalFileName');
    const submitBtn = document.getElementById('submitBtn');

    const uploadSection = document.querySelector('.upload-section');
    const progressSection = document.getElementById('progressSection');
    const resultSection = document.getElementById('resultSection');

    const progressFill = document.getElementById('progressFill');
    const progressText = document.getElementById('progressText');
    const statusMessage = document.getElementById('statusMessage');

    const rgbDownload = document.getElementById('rgbDownload');
    const thermalDownload = document.getElementById('thermalDownload');
    const thermalPlayerContainer = document.getElementById('thermalPlayerContainer');
    const resetBtn = document.getElementById('resetBtn');

    // Video players
    const rgbPlayer = document.getElementById('rgbPlayer');
    const thermalPlayer = document.getElementById('thermalPlayer');

    let currentJobId = null;
    let statusCheckInterval = null;

    // File input change handlers
    rgbVideoInput.addEventListener('change', function(e) {
        if (e.target.files.length > 0) {
            rgbFileName.textContent = e.target.files[0].name;
            rgbFileName.classList.add('selected');
        } else {
            rgbFileName.textContent = '선택된 파일 없음';
            rgbFileName.classList.remove('selected');
        }
    });

    thermalVideoInput.addEventListener('change', function(e) {
        if (e.target.files.length > 0) {
            thermalFileName.textContent = e.target.files[0].name;
            thermalFileName.classList.add('selected');

            // 열화상 파일이 선택되면 카메라 선택 필수
            if (!thermalCameraSelect.value) {
                thermalCameraSelect.focus();
            }
        } else {
            thermalFileName.textContent = '선택된 파일 없음';
            thermalFileName.classList.remove('selected');
        }
    });

    // Drag and drop handlers
    const uploadBoxes = document.querySelectorAll('.upload-box');

    uploadBoxes.forEach((box, index) => {
        box.addEventListener('dragover', function(e) {
            e.preventDefault();
            box.classList.add('dragover');
        });

        box.addEventListener('dragleave', function(e) {
            e.preventDefault();
            box.classList.remove('dragover');
        });

        box.addEventListener('drop', function(e) {
            e.preventDefault();
            box.classList.remove('dragover');

            const files = e.dataTransfer.files;
            if (files.length > 0) {
                const input = index === 0 ? rgbVideoInput : thermalVideoInput;
                const fileNameEl = index === 0 ? rgbFileName : thermalFileName;

                // Check if it's a video file
                if (files[0].type.startsWith('video/')) {
                    input.files = files;
                    fileNameEl.textContent = files[0].name;
                    fileNameEl.classList.add('selected');

                    // 열화상 파일이 드롭되면 카메라 선택 알림
                    if (index === 1 && !thermalCameraSelect.value) {
                        thermalCameraSelect.focus();
                    }
                } else {
                    alert('동영상 파일만 업로드 가능합니다.');
                }
            }
        });
    });

    // Form submit handler
    uploadForm.addEventListener('submit', async function(e) {
        e.preventDefault();

        if (!rgbVideoInput.files.length) {
            alert('RGB 동영상 파일을 선택해주세요.');
            return;
        }

        // 열화상 파일이 있는데 카메라 선택이 없으면 경고
        if (thermalVideoInput.files.length && !thermalCameraSelect.value) {
            alert('열화상 카메라 모델을 선택해주세요.');
            thermalCameraSelect.focus();
            return;
        }

        // Disable submit button
        submitBtn.disabled = true;
        submitBtn.innerHTML = '<span class="spinner"></span> 업로드 중...';

        // Prepare form data
        const formData = new FormData();
        formData.append('rgb_video', rgbVideoInput.files[0]);

        if (thermalVideoInput.files.length) {
            formData.append('thermal_video', thermalVideoInput.files[0]);
            formData.append('thermal_camera', thermalCameraSelect.value);
        }

        try {
            // Upload files
            const response = await fetch('/upload', {
                method: 'POST',
                body: formData
            });

            const data = await response.json();

            if (response.ok) {
                currentJobId = data.job_id;

                // Show progress section
                uploadSection.style.display = 'none';
                progressSection.style.display = 'block';
                progressSection.classList.add('processing');

                // Start checking status
                startStatusCheck(data.has_thermal);
            } else {
                alert(data.error || '업로드 중 오류가 발생했습니다.');
                resetForm();
            }
        } catch (error) {
            console.error('Upload error:', error);
            alert('서버 연결에 실패했습니다.');
            resetForm();
        }
    });

    // Start checking processing status
    function startStatusCheck(hasThermal) {
        statusCheckInterval = setInterval(async () => {
            try {
                const response = await fetch(`/status/${currentJobId}`);
                const data = await response.json();

                if (response.ok) {
                    updateProgress(data);

                    if (data.status === 'completed') {
                        clearInterval(statusCheckInterval);
                        showResults(data, hasThermal);
                    } else if (data.status === 'error') {
                        clearInterval(statusCheckInterval);
                        alert('분석 중 오류가 발생했습니다: ' + data.message);
                        resetToUpload();
                    }
                }
            } catch (error) {
                console.error('Status check error:', error);
            }
        }, 1000);
    }

    // Update progress UI
    function updateProgress(data) {
        const progress = data.progress || 0;
        progressFill.style.width = `${progress}%`;
        progressText.textContent = `${progress}%`;
        statusMessage.textContent = data.message || '분석 중...';
    }

    // Show results with video playback
    function showResults(data, hasThermal) {
        progressSection.style.display = 'none';
        progressSection.classList.remove('processing');
        resultSection.style.display = 'block';

        // Set video sources and download links
        if (data.rgb_output) {
            const rgbVideoUrl = `/stream/${data.rgb_output}`;
            rgbPlayer.src = rgbVideoUrl;
            rgbDownload.href = `/download/${data.rgb_output}`;

            // Auto play RGB video
            rgbPlayer.load();
            rgbPlayer.play().catch(e => console.log('Auto-play prevented:', e));
        }

        if (hasThermal && data.thermal_output) {
            thermalPlayerContainer.style.display = 'block';
            const thermalVideoUrl = `/stream/${data.thermal_output}`;
            thermalPlayer.src = thermalVideoUrl;
            thermalDownload.href = `/download/${data.thermal_output}`;

            // Auto play thermal video
            thermalPlayer.load();
            thermalPlayer.play().catch(e => console.log('Auto-play prevented:', e));
        } else {
            thermalPlayerContainer.style.display = 'none';
        }

        // Scroll to result section
        resultSection.scrollIntoView({ behavior: 'smooth' });
    }

    // Reset form
    function resetForm() {
        submitBtn.disabled = false;
        submitBtn.innerHTML = '<span class="btn-icon">🚀</span> 분석 시작';
    }

    // Reset to upload section
    function resetToUpload() {
        if (statusCheckInterval) {
            clearInterval(statusCheckInterval);
        }

        currentJobId = null;
        progressSection.style.display = 'none';
        resultSection.style.display = 'none';
        uploadSection.style.display = 'block';

        // Stop videos
        rgbPlayer.pause();
        rgbPlayer.src = '';
        thermalPlayer.pause();
        thermalPlayer.src = '';

        // Clear form
        uploadForm.reset();
        rgbFileName.textContent = '선택된 파일 없음';
        rgbFileName.classList.remove('selected');
        thermalFileName.textContent = '선택된 파일 없음';
        thermalFileName.classList.remove('selected');

        resetForm();

        // Scroll to top
        window.scrollTo({ top: 0, behavior: 'smooth' });
    }

    // Reset button handler
    resetBtn.addEventListener('click', function() {
        resetToUpload();
    });
});
