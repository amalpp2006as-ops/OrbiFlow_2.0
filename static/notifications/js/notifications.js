document.addEventListener('DOMContentLoaded', function () {
    const bell = document.getElementById('notificationBell');
    const panel = document.getElementById('notificationPanel');
    const close = document.getElementById('notificationClose');
    const clearAll = document.getElementById('notificationClearAll');
    const menuButton = document.getElementById('notificationMenuButton');
    const menu = document.getElementById('notificationMenu');
    const list = document.getElementById('notificationList');
    const soundToggle = document.getElementById('notificationSoundToggle');
    const sendOpen = document.getElementById('notificationSendOpen');
    const sendForm = document.getElementById('notificationSendForm');
    const broadcastForm = document.getElementById('notificationBroadcastForm');
    const sendCancel = document.getElementById('notificationSendCancel');
    const sendStatus = document.getElementById('notificationSendStatus');

    if (!bell || !panel || !list) return;
    if (clearAll) clearAll.addEventListener('click', function () {
        menu.hidden = true;
        deleteAllNotifications();
    });

    if (menuButton && menu) {
        menuButton.addEventListener('click', function (event) {
            event.stopPropagation();
            menu.hidden = !menu.hidden;
        });
    }

    if (sendOpen && sendForm) {
        sendOpen.addEventListener('click', function () {
            menu.hidden = true;
            sendForm.hidden = !sendForm.hidden;
        });
    }

    if (sendCancel && sendForm) {
        sendCancel.addEventListener('click', function () {
            sendForm.hidden = true;
            broadcastForm.reset();
            sendStatus.textContent = '';
        });
    }

    if (broadcastForm) {
        broadcastForm.addEventListener('submit', function (event) {
            event.preventDefault();

            const submitButton = broadcastForm.querySelector('[type="submit"]');
            submitButton.disabled = true;
            sendStatus.textContent = 'Sending...';

            fetch('/notifications/send-broadcast/', {
                method: 'POST',
                headers: {
                    'X-CSRFToken': getCookie('csrftoken'),
                    'X-Requested-With': 'XMLHttpRequest'
                },
                body: new FormData(broadcastForm),
                credentials: 'same-origin'
            })
            .then(response => response.json().then(data => {
                if (!response.ok) throw new Error(data.message || 'Sending failed.');
                return data;
            }))
            .then(data => {
                sendStatus.textContent = data.message;
                broadcastForm.reset();
                setTimeout(() => {
                    sendForm.hidden = true;
                    sendStatus.textContent = '';
                }, 1500);
                loadNotifications();
            })
            .catch(error => {
                sendStatus.textContent = error.message;
            })
            .finally(() => {
                submitButton.disabled = false;
            });
        });
    }
    const feedUrl = '/notifications/feed/';
    let firstLoad = true;
    let knownIds = new Set();

    soundToggle.checked = localStorage.getItem('notificationSound') === 'true';

    soundToggle.addEventListener('change', function () {
        localStorage.setItem('notificationSound', this.checked);
    });

    bell.addEventListener('click', function () {
        panel.hidden = !panel.hidden;
        bell.setAttribute('aria-expanded', String(!panel.hidden));
    });

    close.addEventListener('click', function () {
        panel.hidden = true;
        bell.setAttribute('aria-expanded', 'false');
    });

    document.addEventListener('click', function (event) {
        if (!panel.contains(event.target) && !bell.contains(event.target)) {
            panel.hidden = true;
            bell.setAttribute('aria-expanded', 'false');
        }
    });

    function playNotificationSound(priority) {
        if (!soundToggle.checked) return;

        try {
            const audio = new AudioContext();
            const oscillator = audio.createOscillator();
            const gain = audio.createGain();

            const frequencies = {
                URGENT: 880,
                IMPORTANT: 660,
                GENERAL: 440
            };

            oscillator.frequency.value = frequencies[priority] || 440;
            oscillator.type = 'sine';
            gain.gain.value = 0.08;

            oscillator.connect(gain);
            gain.connect(audio.destination);

            oscillator.start();
            oscillator.stop(audio.currentTime + 0.18);
            oscillator.onended = () => audio.close();
        } catch (error) {
            console.log('Notification sound unavailable.');
        }
    }

    function updateCounts(counts) {
        document.getElementById('notificationTotal').textContent =
            counts.total || '';

        document.getElementById('urgentCount').textContent =
            counts.urgent || 0;

        document.getElementById('importantCount').textContent =
            counts.important || 0;

        document.getElementById('generalCount').textContent =
            counts.general || 0;

        document.getElementById('notificationSummary').textContent =
            (counts.total || 0) + ' unread notifications';
    }

    let selectedIds = new Set();
    let selectionMode = false;

    function renderNotifications(notifications) {
        list.replaceChildren();
        list.classList.toggle('selection-mode', selectionMode);

        if (!notifications.length) {
            selectedIds.clear();
            const empty = document.createElement('div');
            empty.className = 'notification-empty';
            empty.textContent = 'You have no notifications.';
            list.appendChild(empty);
            return;
        }

        const toolbar = document.createElement('div');
        toolbar.className = 'notification-selection-toolbar';

        const selectButton = document.createElement('button');
        selectButton.type = 'button';
        selectButton.textContent = selectionMode ? 'Cancel' : 'Select';
        selectButton.addEventListener('click', function () {
            selectionMode = !selectionMode;
            if (!selectionMode) selectedIds.clear();
            renderNotifications(notifications);
        });

        toolbar.appendChild(selectButton);

        const deleteSelected = document.createElement('button');
        deleteSelected.type = 'button';
        deleteSelected.textContent = 'Delete Selected';
        deleteSelected.disabled = selectedIds.size === 0;
        deleteSelected.addEventListener('click', deleteSelectedNotifications);

        toolbar.appendChild(deleteSelected);
        list.appendChild(toolbar);

        notifications.forEach(function (item) {
            const element = document.createElement('div');
            element.className =
                'notification-item ' +
                item.priority.toLowerCase() +
                (item.is_read ? '' : ' unread');

            const checkbox = document.createElement('input');
            checkbox.type = 'checkbox';
            checkbox.className = 'notification-select';
            checkbox.checked = selectedIds.has(item.id);
            checkbox.setAttribute('aria-label', 'Select notification');

            checkbox.addEventListener('change', function () {
                if (this.checked) {
                    selectedIds.add(item.id);
                } else {
                    selectedIds.delete(item.id);
                }
                deleteSelected.disabled = selectedIds.size === 0;
            });

            const content = document.createElement(item.link ? 'a' : 'div');
            content.className = 'notification-content';
            if (item.link) content.href = item.link;

            const title = document.createElement('strong');
            title.textContent = item.title;

            const message = document.createElement('p');
            message.textContent = item.message;

            content.append(title, message);

            if (!item.is_read) {
                content.addEventListener('click', function () {
                    markAsRead(item.id);
                });
            }

            const deleteButton = document.createElement('button');
            deleteButton.type = 'button';
            deleteButton.className = 'notification-delete';
            deleteButton.textContent = '×';
            deleteButton.title = 'Delete notification';

            deleteButton.addEventListener('click', function (event) {
                event.preventDefault();
                event.stopPropagation();
                deleteNotification(item.id);
            });

            element.append(checkbox, content, deleteButton);
            list.appendChild(element);
        });
    }

    function deleteSelectedNotifications() {
        if (!selectedIds.size) return;

        if (!confirm('Delete the selected notifications?')) return;

        const ids = Array.from(selectedIds);

        Promise.all(ids.map(function (id) {
            return fetch('/notifications/delete/' + id + '/', {
                method: 'POST',
                headers: {
                    'X-CSRFToken': getCookie('csrftoken'),
                    'X-Requested-With': 'XMLHttpRequest'
                },
                credentials: 'same-origin'
            }).then(response => {
                if (!response.ok) throw new Error('Could not delete notification ' + id);
                return response.json();
            });
        }))
        .then(function () {
            selectedIds.clear();
            loadNotifications();
        })
        .catch(error => {
            console.error('Delete selected notifications:', error);
            loadNotifications();
        });
    }
    function deleteNotification(id) {
        fetch('/notifications/delete/' + id + '/', {
            method: 'POST',
            headers: {
                'X-CSRFToken': getCookie('csrftoken'),
                'X-Requested-With': 'XMLHttpRequest'
            },
            credentials: 'same-origin'
        })
        .then(response => {
            if (!response.ok) throw new Error('Delete failed');
            return response.json();
        })
        .then(() => loadNotifications())
        .catch(error => console.error('Delete notification:', error));
    }

    function deleteAllNotifications() {
        if (!confirm('Delete all your notifications? This cannot be undone.')) {
            return;
        }

        fetch('/notifications/delete-all/', {
            method: 'POST',
            headers: {
                'X-CSRFToken': getCookie('csrftoken'),
                'X-Requested-With': 'XMLHttpRequest'
            },
            credentials: 'same-origin'
        })
        .then(response => {
            if (!response.ok) throw new Error('Delete all failed');
            return response.json();
        })
        .then(() => loadNotifications())
        .catch(error => console.error('Delete all notifications:', error));
    }
    function getCookie(name) {
        const cookies = document.cookie.split(';');

        for (const cookie of cookies) {
            const trimmed = cookie.trim();

            if (trimmed.startsWith(name + '=')) {
                return decodeURIComponent(trimmed.substring(name.length + 1));
            }
        }

        return '';
    }

    function markAsRead(id) {
        fetch('/notifications/read/' + id + '/', {
            method: 'POST',
            headers: {
                'X-CSRFToken': getCookie('csrftoken'),
                'X-Requested-With': 'XMLHttpRequest'
            },
            credentials: 'same-origin'
        }).then(function (response) {
            if (response.ok) loadNotifications();
        });
    }

    function showToast(item) {
        let container = document.getElementById('notificationToastContainer');

        if (!container) {
            container = document.createElement('div');
            container.id = 'notificationToastContainer';
            container.style.cssText =
                'position:fixed;top:95px;right:20px;z-index:2000;' +
                'width:min(350px,calc(100vw - 30px));';
            document.body.appendChild(container);
        }

        const toast = document.createElement('div');
        toast.className = 'notification-toast ' + item.priority.toLowerCase();
        toast.style.cssText =
            'position:relative;margin-bottom:12px;padding:16px 38px 16px 16px;' +
            'border:1px solid rgba(145,171,211,.2);border-left:4px solid;' +
            'border-radius:12px;background:#142135;color:#fff;' +
            'box-shadow:0 8px 25px rgba(0,0,0,.3);';

        const title = document.createElement('strong');
        title.textContent = item.title;
        title.style.display = 'block';

        const message = document.createElement('p');
        message.textContent = item.message;
        message.style.cssText =
            'margin:6px 0 0;color:#b8c5d8;font-size:13px;';

        const dismiss = document.createElement('button');
        dismiss.type = 'button';
        dismiss.textContent = '×';
        dismiss.setAttribute('aria-label', 'Dismiss notification');
        dismiss.style.cssText =
            'position:absolute;top:8px;right:12px;border:0;' +
            'background:transparent;color:#b8c5d8;font-size:22px;cursor:pointer;';

        const borders = {
            URGENT: '#ef5350',
            IMPORTANT: '#f4c542',
            GENERAL: '#36bd83'
        };

        toast.style.borderLeftColor = borders[item.priority] || borders.GENERAL;

        dismiss.addEventListener('click', () => toast.remove());

        toast.append(title, message, dismiss);
        container.appendChild(toast);

        setTimeout(() => {
            toast.remove();
        }, 6000);
    }
    function loadNotifications() {
        fetch(feedUrl, {
            credentials: 'same-origin'
        })
        .then(response => {
            if (!response.ok) throw new Error('Notification request failed');
            return response.json();
        })
        .then(data => {
            data.notifications.forEach(function (item) {
                if (!firstLoad && !knownIds.has(item.id)) {
                    playNotificationSound(item.priority);
                    showToast(item);
                }

                knownIds.add(item.id);
            });

            updateCounts(data.counts);
            renderNotifications(data.notifications);
            firstLoad = false;
        })
        .catch(error => console.error('Notifications:', error));
    }

    loadNotifications();
    setInterval(loadNotifications, 15000);
});









