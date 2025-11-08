import pygame
import time
import os
import json
import sys
import subprocess
import random
from datetime import datetime

# Define relay pins (BCM numbering) - 8 устройств
RELAY_PINS = {
    'heater_vent': 13,  # Вентилятор с ТЭНом 
    'room1': 6,        # Демпфер комнаты 1 
    'room2': 5,        # Демпфер комнаты 2 
    'room3': 20,        # Демпфер комнаты 3
    'room4': 21,        # Демпфер комнаты 4 
    'room5': 26,        # Демпфер комнаты 5 
    'supply': 16        # Приточная вентиляция 
}

# Temperature sensor setup
base_dir = '/sys/bus/w1/devices/'
sensor_ids = {
    'room1': '28-0b2396934aee',
    'room2': '28-0b2396b717c8',
    'room3': '28-00000036fd20',
    'room4': '28-0b2396b8f8d6',
    'room5': '28-0b23965334fa'
}

# Default temperature settings
DEFAULT_SETTINGS = {
    'room1': {'min_temp': 15, 'max_temp': 25, 'manual_heat': False, 'manual_cool': False},
    'room2': {'min_temp': 15, 'max_temp': 25, 'manual_heat': False, 'manual_cool': False},
    'room3': {'min_temp': 15, 'max_temp': 25, 'manual_heat': False, 'manual_cool': False},
    'room4': {'min_temp': 15, 'max_temp': 25, 'manual_heat': False, 'manual_cool': False},
    'room5': {'min_temp': 15, 'max_temp': 25, 'manual_heat': False, 'manual_cool': False}
}

# Глобальные переменные для симуляции температур
simulated_temps = {
    'room1': 22.0,
    'room2': 21.5, 
    'room3': 23.0,
    'room4': 22.5,
    'room5': 21.0
}

# Время работы обогрева/охлаждения для эффекта нагрева/охлаждения
heating_cooling_times = {room: 0 for room in sensor_ids.keys()}
last_temp_change = 0

# Функция для принудительного сброса GPIO пинов
def reset_gpio_pins():
    """Принудительный сброс всех используемых GPIO пинов"""
    print("Resetting GPIO pins to default state...")
    
    for pin_name, pin_number in RELAY_PINS.items():
        try:
            # 1. Сначала попробуем отключить пин через sysfs (если он был экспортирован)
            try:
                with open(f'/sys/class/gpio/unexport', 'w') as f:
                    f.write(str(pin_number))
                print(f"Unexported GPIO {pin_number}")
            except:
                pass  # Игнорируем ошибки, если пин не был экспортирован
            
            # 2. Используем raspi-gpio для установки пина в выходной режим с низким уровнем
            result = subprocess.run(['raspi-gpio', 'set', str(pin_number), 'op', 'dl'], 
                                  capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                print(f"Reset GPIO {pin_number} to output low")
            else:
                print(f"Failed to reset GPIO {pin_number}: {result.stderr}")
                
            # 3. Небольшая задержка между пинами
            time.sleep(0.1)
            
        except Exception as e:
            print(f"Error resetting GPIO {pin_number}: {e}")
    
    print("GPIO reset completed")

# Try to import GPIOzero with error handling
try:
    from gpiozero import OutputDevice
    GPIOZERO_AVAILABLE = True
    print("GPIOzero library imported successfully")
except ImportError as e:
    print(f"Error importing GPIOzero: {e}")
    print("Running without GPIO control")
    GPIOZERO_AVAILABLE = False

# Сбрасываем GPIO пины перед инициализацией
reset_gpio_pins()

# Initialize GPIO with gpiozero
relay_devices = {}
gpio_initialized = False

if GPIOZERO_AVAILABLE:
    try:
        # Initialize all relay devices with error handling
        for name, pin in RELAY_PINS.items():
            try:
                # Проверяем, что pin является целым числом
                if not isinstance(pin, int):
                    print(f"Invalid pin number {pin} for {name}. Must be integer.")
                    continue
                
                # Для реле, активируемых LOW уровнем: active_high=False
                relay_devices[name] = OutputDevice(pin, active_high=False, initial_value=False)
                print(f"Initialized relay {name} on GPIO {pin}")
                
            except Exception as e:
                print(f"Error initializing relay {name} on GPIO {pin}: {e}")
                # Create a mock device for simulation
                relay_devices[name] = None
        
        # Проверяем, что хотя бы одно реле инициализировано
        if any(device is not None for device in relay_devices.values()):
            gpio_initialized = True
            print("GPIO initialized successfully with gpiozero")
        else:
            print("No relays initialized, running without GPIO control")
        
    except Exception as e:
        print(f"Error initializing GPIO with gpiozero: {e}")
        print("Running without GPIO control")
else:
    print("GPIOzero not available, running without GPIO control")

# Load and save settings
def load_settings():
    try:
        with open('climate_settings.json', 'r') as f:
            return json.load(f)
    except:
        return DEFAULT_SETTINGS.copy()

def save_settings(settings):
    with open('climate_settings.json', 'w') as f:
        json.dump(settings, f, indent=4)

# Temperature reading functions - РЕАЛИСТИЧНАЯ СИМУЛЯЦИЯ
def read_temp(sensor_id):
    """Реалистичная симуляция температуры с эффектом нагрева/охлаждения"""
    # Определяем комнату по sensor_id
    room = None
    for r, sid in sensor_ids.items():
        if sid == sensor_id:
            room = r
            break
    
    if room and room in simulated_temps:
        # Добавляем небольшую случайную вариацию ±0.1°C для реалистичности
        variation = random.uniform(-0.1, 0.1)
        return simulated_temps[room] + variation
    else:
        # Возвращаем базовую температуру
        return 22.0

def calculate_target_temperature(min_temp, max_temp):
    """Вычисляет целевую температуру как среднюю между min и max"""
    return (min_temp + max_temp) / 2.0

def update_simulated_temperatures(room_states, user_settings):
    """Обновление симулированных температур с эффектом нагрева/охлаждения"""
    global last_temp_change, simulated_temps, heating_cooling_times
    
    current_time = time.time()
    
    # Обновляем температуры каждые 30 секунд
    if current_time - last_temp_change >= 30:
        for room in simulated_temps.keys():
            current_temp = simulated_temps[room]
            min_temp = user_settings[room]['min_temp']
            max_temp = user_settings[room]['max_temp']
            target_temp = calculate_target_temperature(min_temp, max_temp)
            
            # Базовое изменение температуры (медленный дрейф)
            base_change = random.uniform(-0.1, 0.1)
            
            # Эффект от работы систем
            system_effect = 0.0
            
            if room_states[room]['heating']:
                # Нагрев: +0.8°C за 10 минут работы
                system_effect = 0.8
                heating_cooling_times[room] = min(heating_cooling_times[room] + 30, 600)  # макс 10 минут
                
                # Автоматическое выключение при достижении целевой температуры
                if current_temp >= target_temp:
                    print(f"[AUTO] Heating stopped for {room}. Reached target: {target_temp}°C")
                    room_states[room]['heating'] = False
                    
            elif room_states[room]['cooling']:
                # Охлаждение: -0.8°C за 10 минут работы  
                system_effect = -0.8
                heating_cooling_times[room] = min(heating_cooling_times[room] + 30, 600)  # макс 10 минут
                
                # Автоматическое выключение при достижении целевой температуры
                if current_temp <= target_temp:
                    print(f"[AUTO] Cooling stopped for {room}. Reached target: {target_temp}°C")
                    room_states[room]['cooling'] = False
            else:
                # Постепенное возвращение к нормальной температуре
                if heating_cooling_times[room] > 0:
                    # Медленный возврат к целевой температуре
                    temp_diff = target_temp - current_temp
                    system_effect = temp_diff * 0.1  # Плавный возврат
                    heating_cooling_times[room] = max(heating_cooling_times[room] - 30, 0)
            
            # Общее изменение температуры
            total_change = base_change + (system_effect * (heating_cooling_times[room] / 600.0))
            
            # Применяем изменение
            new_temp = current_temp + total_change
            
            # Ограничиваем диапазон разумными значениями
            new_temp = max(10.0, min(35.0, new_temp))
            
            simulated_temps[room] = round(new_temp, 2)
            
            # Логируем значительные изменения
            if abs(total_change) > 0.2:
                print(f"[TEMP] {room}: {current_temp:.1f}°C → {simulated_temps[room]:.1f}°C (target: {target_temp:.1f}°C)")
        
        last_temp_change = current_time

# Relay control
def set_relay(relay_name, state):
    """Set relay state (True=ON, False=OFF)"""
    if not gpio_initialized or relay_name not in relay_devices or relay_devices[relay_name] is None:
        print(f"GPIO not initialized - {relay_name} set to {'ON' if state else 'OFF'}")
        return True
        
    try:
        relay = relay_devices[relay_name]
        if state:
            relay.on()
        else:
            relay.off()
        
        print(f"[RELAY] {relay_name} set to {'ON' if state else 'OFF'}")
        return True
    except Exception as e:
        print(f"Error controlling relay {relay_name}: {e}")
        return False

# Test all relays
def test_all_relays():
    """Test all relays by turning them on and off sequentially"""
    print("Testing all relays...")
    
    # Turn all relays off first
    for name in RELAY_PINS.keys():
        set_relay(name, False)
    time.sleep(1)
    
    # Test each relay one by one
    for name in RELAY_PINS.keys():
        print(f"Testing {name}...")
        set_relay(name, True)  # Turn on
        time.sleep(2)  # Keep on for 2 seconds
        set_relay(name, False)  # Turn off
        time.sleep(1)  # Pause between relays
    
    print("Relay test completed")

# Main application class
class ClimateControlApp:
    def __init__(self):
        pygame.init()
        self.width, self.height = 800, 480
        self.screen = pygame.display.set_mode((self.width, self.height))
        pygame.display.set_caption("Climate Control System")
        
        self.clock = pygame.time.Clock()
        self.font_large = pygame.font.SysFont(None, 36)
        self.font_medium = pygame.font.SysFont(None, 28)
        self.font_small = pygame.font.SysFont(None, 22)
        
        self.settings = load_settings()
        self.current_screen = "main"
        self.selected_room = None
        self.temperatures = {}
        self.room_states = {room: {'cooling': False, 'heating': False} for room in sensor_ids.keys()}
        
        # System state
        self.ac_active = False
        self.heater_active = False
        
        # Colors
        self.colors = {
            'background': (240, 240, 240),
            'text': (0, 0, 0),
            'button': (200, 200, 200),
            'button_hover': (180, 180, 180),
            'active': (0, 200, 0),
            'inactive': (200, 0, 0),
            'hot': (255, 100, 100),
            'cold': (100, 100, 255),
            'normal': (100, 200, 100)
        }
        
        self.last_temp_update = 0
        self.last_control_update = 0
        
        # Test relays on startup
        test_all_relays()
        
    def get_room_status_text(self, room):
        """Get text description of room status"""
        if self.settings[room]['manual_heat']:
            return "Ручной обогрев"
        elif self.settings[room]['manual_cool']:
            return "Ручное охлаждение"
        elif self.room_states[room]['heating']:
            return "Авто обогрев"
        elif self.room_states[room]['cooling']:
            return "Авто охлаждение"
        else:
            temp = self.temperatures.get(room)
            if temp is None:
                return "Нет данных"
            elif temp > self.settings[room]['max_temp']:
                return "Слишком жарко"
            elif temp < self.settings[room]['min_temp']:
                return "Слишком холодно"
            else:
                return "Норма"
    
    def get_room_status_color(self, room):
        """Get color for room status"""
        if self.settings[room]['manual_heat'] or self.room_states[room]['heating']:
            return self.colors['hot']
        elif self.settings[room]['manual_cool'] or self.room_states[room]['cooling']:
            return self.colors['cold']
        else:
            temp = self.temperatures.get(room)
            if temp is None:
                return self.colors['text']
            elif temp > self.settings[room]['max_temp']:
                return self.colors['hot']
            elif temp < self.settings[room]['min_temp']:
                return self.colors['cold']
            else:
                return self.colors['normal']
        
    def draw_main_screen(self):
        self.screen.fill(self.colors['background'])
        
        # Title
        title = self.font_large.render("Climate Control System", True, self.colors['text'])
        self.screen.blit(title, (20, 20))
        
        # Time
        time_text = self.font_medium.render(datetime.now().strftime('%Y-%m-%d %H:%M:%S'), True, self.colors['text'])
        self.screen.blit(time_text, (self.width - time_text.get_width() - 20, 20))
        
        # GPIO status
        status_text = self.font_small.render(f"GPIO Status: {'Active' if gpio_initialized else 'Inactive'}", True, self.colors['text'])
        self.screen.blit(status_text, (20, 60))
        
        # System status
        system_status = f"AC: {'ON' if self.ac_active else 'OFF'}, Heater: {'ON' if self.heater_active else 'OFF'}"
        system_text = self.font_small.render(system_status, True, self.colors['text'])
        self.screen.blit(system_text, (20, 85))
        
        # Room temperatures and status
        y_pos = 120
        for room in sensor_ids.keys():
            temp = self.temperatures.get(room)
            min_temp = self.settings[room]['min_temp']
            max_temp = self.settings[room]['max_temp']
            target_temp = calculate_target_temperature(min_temp, max_temp)
            
            # Determine color based on temperature
            if temp is not None:
                if temp > self.settings[room]['max_temp']:
                    color = self.colors['hot']
                    status = "TOO HOT"
                elif temp < self.settings[room]['min_temp']:
                    color = self.colors['cold']
                    status = "TOO COLD"
                else:
                    color = self.colors['normal']
                    status = "NORMAL"
                
                # Room temperature
                temp_text = self.font_medium.render(f"{room}: {temp:.1f}°C", True, color)
                self.screen.blit(temp_text, (50, y_pos))
                
                # Target temperature
                target_text = self.font_small.render(f"Target: {target_temp:.1f}°C", True, self.colors['text'])
                self.screen.blit(target_text, (250, y_pos))
                
                # System status indicators
                status_y = y_pos + 25
                if self.room_states[room]['cooling']:
                    cooling_text = self.font_small.render("❄️ Cooling", True, (0, 0, 255))
                    self.screen.blit(cooling_text, (250, status_y))
                elif self.room_states[room]['heating']:
                    heating_text = self.font_small.render("🔥 Heating", True, (255, 0, 0))
                    self.screen.blit(heating_text, (250, status_y))
                
                # Manual mode indicators
                if self.settings[room]['manual_heat']:
                    manual_text = self.font_small.render("🔧 Manual Heat", True, (255, 165, 0))
                    self.screen.blit(manual_text, (400, y_pos))
                elif self.settings[room]['manual_cool']:
                    manual_text = self.font_small.render("🔧 Manual Cool", True, (255, 165, 0))
                    self.screen.blit(manual_text, (400, y_pos))
                
                # Settings button
                btn_rect = pygame.Rect(600, y_pos, 150, 40)
                pygame.draw.rect(self.screen, self.colors['button'], btn_rect)
                btn_text = self.font_small.render("Settings", True, self.colors['text'])
                self.screen.blit(btn_text, (btn_rect.x + 10, btn_rect.y + 10))
            else:
                # No temperature data
                error_text = self.font_medium.render(f"{room}: No data", True, self.colors['inactive'])
                self.screen.blit(error_text, (50, y_pos))
                
                # Settings button
                btn_rect = pygame.Rect(600, y_pos, 150, 40)
                pygame.draw.rect(self.screen, self.colors['button'], btn_rect)
                btn_text = self.font_small.render("Settings", True, self.colors['text'])
                self.screen.blit(btn_text, (btn_rect.x + 10, btn_rect.y + 10))
            
            y_pos += 60
            
        # System status
        system_y = self.height - 60
        active_rooms = []
        for room, state in self.room_states.items():
            if state['cooling'] or state['heating']:
                active_rooms.append(room)
        
        if active_rooms:
            status_text = f"Active: {', '.join(active_rooms)}"
        else:
            status_text = "System Status: Idle"
        
        system_text = self.font_medium.render(status_text, True, self.colors['text'])
        self.screen.blit(system_text, (50, system_y))
        
    def draw_room_settings(self):
        self.screen.fill(self.colors['background'])
        
        if not self.selected_room:
            return
            
        room = self.selected_room
        temp = self.temperatures.get(room, 0)
        min_temp = self.settings[room]['min_temp']
        max_temp = self.settings[room]['max_temp']
        target_temp = calculate_target_temperature(min_temp, max_temp)
        
        # Title
        title = self.font_large.render(f"{room} Settings", True, self.colors['text'])
        self.screen.blit(title, (20, 20))
        
        # Back button - в верхнем правом углу
        back_btn = pygame.Rect(self.width - 170, 20, 150, 60)
        pygame.draw.rect(self.screen, (255, 100, 100), back_btn)
        back_text = self.font_medium.render("Назад", True, (255, 255, 255))
        self.screen.blit(back_text, (back_btn.x + 40, back_btn.y + 20))
        
        # Current temperature
        if temp is not None:
            temp_text = self.font_medium.render(f"Текущая: {temp:.1f}°C", True, self.colors['text'])
            self.screen.blit(temp_text, (20, 70))
            
            # Target temperature
            target_text = self.font_medium.render(f"Целевая: {target_temp:.1f}°C", True, self.colors['text'])
            self.screen.blit(target_text, (20, 100))
        
        # Room status
        status_text = self.font_medium.render(f"Статус: {self.get_room_status_text(room)}", True, self.get_room_status_color(room))
        self.screen.blit(status_text, (20, 140))
        
        # Status indicator
        status_indicator_size = 20
        status_indicator = pygame.Rect(200, 145, status_indicator_size, status_indicator_size)
        pygame.draw.rect(self.screen, self.get_room_status_color(room), status_indicator)
        
        # Min temperature setting
        min_text = self.font_medium.render(f"Мин. темп.: {self.settings[room]['min_temp']}°C", True, self.colors['text'])
        self.screen.blit(min_text, (20, 180))
        
        # Min temp buttons
        min_up_btn = pygame.Rect(300, 180, 40, 40)
        min_down_btn = pygame.Rect(350, 180, 40, 40)
        
        pygame.draw.rect(self.screen, self.colors['button'], min_up_btn)
        pygame.draw.rect(self.screen, self.colors['button'], min_down_btn)
        
        self.screen.blit(self.font_medium.render("+", True, self.colors['text']), (min_up_btn.x + 15, min_up_btn.y + 10))
        self.screen.blit(self.font_medium.render("-", True, self.colors['text']), (min_down_btn.x + 15, min_down_btn.y + 10))
        
        # Max temperature setting
        max_text = self.font_medium.render(f"Макс. темп.: {self.settings[room]['max_temp']}°C", True, self.colors['text'])
        self.screen.blit(max_text, (20, 240))
        
        # Max temp buttons
        max_up_btn = pygame.Rect(300, 240, 40, 40)
        max_down_btn = pygame.Rect(350, 240, 40, 40)
        
        pygame.draw.rect(self.screen, self.colors['button'], max_up_btn)
        pygame.draw.rect(self.screen, self.colors['button'], max_down_btn)
        
        self.screen.blit(self.font_medium.render("+", True, self.colors['text']), (max_up_btn.x + 15, max_up_btn.y + 10))
        self.screen.blit(self.font_medium.render("-", True, self.colors['text']), (max_down_btn.x + 15, max_down_btn.y + 10))
        
        # Manual control buttons
        heat_btn = pygame.Rect(20, 300, 150, 60)
        cool_btn = pygame.Rect(200, 300, 150, 60)
        
        heat_color = self.colors['active'] if self.settings[room]['manual_heat'] else self.colors['button']
        cool_color = self.colors['active'] if self.settings[room]['manual_cool'] else self.colors['button']
        
        pygame.draw.rect(self.screen, heat_color, heat_btn)
        pygame.draw.rect(self.screen, cool_color, cool_btn)
        
        self.screen.blit(self.font_medium.render("Ручной обогрев", True, self.colors['text']), (heat_btn.x + 10, heat_btn.y + 20))
        self.screen.blit(self.font_medium.render("Ручное охлаждение", True, self.colors['text']), (cool_btn.x + 10, cool_btn.y + 20))
        
    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False
                
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE and self.current_screen == "settings":
                    self.current_screen = "main"
                    save_settings(self.settings)
                    return True
                    
            elif event.type == pygame.MOUSEBUTTONDOWN:
                pos = pygame.mouse.get_pos()
                
                if self.current_screen == "main":
                    # Check if any settings button was clicked
                    y_pos = 120
                    for room in sensor_ids.keys():
                        btn_rect = pygame.Rect(600, y_pos, 150, 40)
                        if btn_rect.collidepoint(pos):
                            self.selected_room = room
                            self.current_screen = "settings"
                            break
                        y_pos += 60
                        
                elif self.current_screen == "settings":
                    if not self.selected_room:
                        continue
                        
                    room = self.selected_room
                    
                    # Back button - обновленные координаты
                    back_btn = pygame.Rect(self.width - 170, 20, 150, 60)
                    if back_btn.collidepoint(pos):
                        self.current_screen = "main"
                        save_settings(self.settings)
                        continue
                    
                    # Min temperature buttons
                    min_up_btn = pygame.Rect(300, 180, 40, 40)
                    min_down_btn = pygame.Rect(350, 180, 40, 40)
                    
                    if min_up_btn.collidepoint(pos):
                        self.settings[room]['min_temp'] += 1
                    elif min_down_btn.collidepoint(pos):
                        self.settings[room]['min_temp'] -= 1
                    
                    # Max temperature buttons
                    max_up_btn = pygame.Rect(300, 240, 40, 40)
                    max_down_btn = pygame.Rect(350, 240, 40, 40)
                    
                    if max_up_btn.collidepoint(pos):
                        self.settings[room]['max_temp'] += 1
                    elif max_down_btn.collidepoint(pos):
                        self.settings[room]['max_temp'] -= 1
                    
                    # Manual control buttons
                    heat_btn = pygame.Rect(20, 300, 150, 60)
                    cool_btn = pygame.Rect(200, 300, 150, 60)
                    
                    if heat_btn.collidepoint(pos):
                        self.settings[room]['manual_heat'] = not self.settings[room]['manual_heat']
                        if self.settings[room]['manual_heat']:
                            self.settings[room]['manual_cool'] = False
                    elif cool_btn.collidepoint(pos):
                        self.settings[room]['manual_cool'] = not self.settings[room]['manual_cool']
                        if self.settings[room]['manual_cool']:
                            self.settings[room]['manual_heat'] = False
    
        return True
        
    def update_temperatures(self):
        current_time = time.time()
        if current_time - self.last_temp_update >= 5:  # Update every 5 seconds
            # Обновляем симулированные температуры с эффектом нагрева/охлаждения
            update_simulated_temperatures(self.room_states, self.settings)
            
            # Читаем температуры для всех комнат
            for room, sensor_id in sensor_ids.items():
                self.temperatures[room] = read_temp(sensor_id)
            self.last_temp_update = current_time
            
    def control_climate(self):
        current_time = time.time()
        if current_time - self.last_control_update >= 10:  # Control every 10 seconds
            cooling_needed = False
            heating_needed = False
            
            # First, check what each room needs
            for room, sensor_id in sensor_ids.items():
                temp = self.temperatures.get(room)
                if temp is None:
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] Room {room}: No temperature data")
                    continue
                    
                min_temp = self.settings[room]['min_temp']
                max_temp = self.settings[room]['max_temp']
                target_temp = calculate_target_temperature(min_temp, max_temp)
                
                # Reset room states (кроме тех, что работают в автоматическом режиме)
                if not self.settings[room]['manual_heat'] and not self.settings[room]['manual_cool']:
                    # Автоматический режим - сбрасываем состояния
                    self.room_states[room]['cooling'] = False
                    self.room_states[room]['heating'] = False
                
                # Manual control has priority
                if self.settings[room]['manual_heat']:
                    heating_needed = True
                    self.room_states[room]['heating'] = True
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] Manual heating requested for {room}")
                    
                elif self.settings[room]['manual_cool']:
                    cooling_needed = True
                    self.room_states[room]['cooling'] = True
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] Manual cooling requested for {room}")
                
                # Automatic control with hysteresis
                elif temp > max_temp + 0.5:  # +0.5°C гистерезис для включения
                    cooling_needed = True
                    self.room_states[room]['cooling'] = True
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] Cooling needed for {room}. Temp: {temp:.1f}°C > {max_temp + 0.5}°C")
                    
                elif temp < min_temp - 0.5:  # -0.5°C гистерезис для включения
                    heating_needed = True
                    self.room_states[room]['heating'] = True
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] Heating needed for {room}. Temp: {temp:.1f}°C < {min_temp - 0.5}°C")
            
            # Control main systems (AC and Heater)
            if cooling_needed:
                set_relay('ac', True)
                self.ac_active = True
            else:
                set_relay('ac', False)
                self.ac_active = False
                
            if heating_needed:
                set_relay('heater_vent', True)
                set_relay('supply', True)
                self.heater_active = True
            else:
                set_relay('heater_vent', False)
                set_relay('supply', False)
                self.heater_active = False
            
            # Control individual room dampers
            for room in sensor_ids.keys():
                if self.room_states[room]['cooling'] and self.ac_active:
                    set_relay(room, True)
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] Cooling damper OPEN for {room}")
                elif self.room_states[room]['heating'] and self.heater_active:
                    set_relay(room, True)
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] Heating damper OPEN for {room}")
                else:
                    set_relay(room, False)
                
            self.last_control_update = current_time
            
    def run(self):
        running = True
        while running:
            running = self.handle_events()
            
            self.update_temperatures()
            self.control_climate()
            
            if self.current_screen == "main":
                self.draw_main_screen()
            elif self.current_screen == "settings":
                self.draw_room_settings()
                
            pygame.display.flip()
            self.clock.tick(30)
            
        # Cleanup
        save_settings(self.settings)
        # Turn off all relays on exit
        for name in relay_devices:
            set_relay(name, False)
        pygame.quit()

# Run the application
if __name__ == "__main__":
    app = ClimateControlApp()
    app.run()