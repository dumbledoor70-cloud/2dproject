"""운론천하: 주사위로 영토를 넓히는 2인 턴제 보드게임."""
import random
import sys
import tkinter as tk
from tkinter import ttk
from pathlib import Path
try:
    import winsound
except ImportError:
    winsound = None


BOARD_SIZE = 7
MAX_TURNS = 40
EFFECTS = ("안개", "보급", "전염병")
GAMEPLAY_FONT = "궁서체"
PLAYER_NAMES = {1: "광개토대왕", 2: "칭기즈 칸"}
PLAYER_KEY_BINDINGS = {
    1: {
        "w": ("direction", "북"), "d": ("direction", "동"),
        "s": ("direction", "남"), "a": ("direction", "서"),
        "space": ("move",), "q": ("deploy",), "e": ("transfer",),
        "f": ("finish_deployment",), "r": ("surrender",),
    },
    2: {
        "Up": ("direction", "북"), "Right": ("direction", "동"),
        "Down": ("direction", "남"), "Left": ("direction", "서"),
        "Return": ("move",), "o": ("deploy",), "p": ("transfer",),
        "i": ("finish_deployment",), "x": ("surrender",),
    },
}


class UnRonCheonHa:
    """게임 보드와 플레이어 상태를 보관한다."""

    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        self.turn = 1
        self.current_player = 1
        self.winner = None
        self.last_message = "이동 방향을 정하기 전에 병력을 자신의 영토에 배치할 수 있습니다."
        self.last_dice_roll = None
        self.last_player_movement = None
        self.last_board_events = []
        self.players = {
            1: {"position": (0, 0), "troops": 700, "skip": False, "forts": 0},
            2: {"position": (6, 6), "troops": 800, "skip": False, "forts": 0},
        }
        self.board = [[{"kind": "land", "owner": 0, "effect": None, "garrison": 0}
                       for _ in range(BOARD_SIZE)] for _ in range(BOARD_SIZE)]
        self.ships = {}
        self.pending_ship = None
        self.last_ship_trip = None
        self.setup_board()

    def setup_board(self):
        """본성, 거점, 특수 칸을 무작위로 배치한다."""
        self.board[0][0].update(kind="base", owner=1)
        self.board[6][6].update(kind="base", owner=2)
        rows = list(range(1, BOARD_SIZE - 1))
        columns = list(range(1, BOARD_SIZE - 1))
        self.rng.shuffle(rows)
        self.rng.shuffle(columns)
        fort_positions = list(zip(rows[:3], columns[:3]))
        for r, c in fort_positions:
            self.board[r][c]["kind"] = "fort"
        occupied = {(0, 0), (6, 6), *fort_positions}
        available = [(r, c) for r in range(BOARD_SIZE) for c in range(BOARD_SIZE)
                     if (r, c) not in occupied]
        self.rng.shuffle(available)
        special = available[:6]
        for i, (r, c) in enumerate(special):
            self.board[r][c]["effect"] = EFFECTS[i // 2]
        self.ships = {position: {"available": True} for position in available[6:8]}

    def territory_count(self, player_id):
        """플레이어가 소유한 전체 영토 수와 거점 수를 반환한다."""
        owned = [tile for row in self.board for tile in row if tile["owner"] == player_id]
        forts = sum(tile["kind"] == "fort" for tile in owned)
        return len(owned), forts

    def deploy(self, position, amount):
        """현재 병력을 보유한 영토에 주둔 병력으로 옮긴다."""
        if self.winner is not None:
            return "게임이 이미 끝났습니다."
        self.last_deployment = None
        player_id = self.current_player
        player = self.players[player_id]
        if not (isinstance(position, tuple) and len(position) == 2
                and all(isinstance(value, int) for value in position)
                and 0 <= position[0] < BOARD_SIZE and 0 <= position[1] < BOARD_SIZE):
            return "병력을 배치할 영토를 선택하세요."
        if self.board[position[0]][position[1]]["owner"] != player_id:
            return "병력은 자신의 영토에만 배치할 수 있습니다."
        if not isinstance(amount, int) or amount < 100 or amount % 100 or amount > player["troops"]:
            return "배치 병력은 보유 병력 안에서 100명 단위로 정하세요."
        tile = self.board[position[0]][position[1]]
        tile["garrison"] += amount
        player["troops"] -= amount
        origin = (0, 0) if player_id == 1 else (BOARD_SIZE - 1, BOARD_SIZE - 1)
        steps = max(1, abs(position[0] - origin[0]) + abs(position[1] - origin[1]))
        self.last_deployment = {"player_id": player_id, "origin": origin,
                               "destination": position, "steps": steps,
                               "motion": "territory"}
        return f"({position[0] + 1}, {position[1] + 1}) 영토에 병력 {amount}명을 배치했습니다."

    def transfer_garrison(self, source, destination, amount):
        """주둔 병력을 자기 영토나 플레이어의 출정 병력으로 옮긴다."""
        if self.winner is not None:
            return "게임이 이미 끝났습니다."
        self.last_deployment = None
        player_id = self.current_player
        valid_positions = lambda position: (
            isinstance(position, tuple) and len(position) == 2
            and all(isinstance(value, int) for value in position)
            and 0 <= position[0] < BOARD_SIZE and 0 <= position[1] < BOARD_SIZE
        )
        to_player = destination == "player"
        if not valid_positions(source) or (not to_player and not valid_positions(destination)):
            return "병력을 옮길 출발지와 도착지를 선택하세요."
        if not to_player and source == destination:
            return "병력 출발지와 도착지는 서로 다른 영토여야 합니다."
        source_tile = self.board[source[0]][source[1]]
        destination_tile = None if to_player else self.board[destination[0]][destination[1]]
        if source_tile["owner"] != player_id or (destination_tile and destination_tile["owner"] != player_id):
            return "병력은 자신의 영토와 플레이어 사이에서만 옮길 수 있습니다."
        if not isinstance(amount, int) or amount < 100 or amount % 100 or amount > source_tile["garrison"]:
            return "이동 병력은 출발지에 배치된 병력 안에서 100명 단위로 정하세요."
        source_tile["garrison"] -= amount
        if to_player:
            destination = self.players[player_id]["position"]
            self.players[player_id]["troops"] += amount
        else:
            destination_tile["garrison"] += amount
        steps = max(1, abs(destination[0] - source[0]) + abs(destination[1] - source[1]))
        self.last_deployment = {"player_id": player_id, "origin": source,
                                "destination": destination, "steps": steps,
                                "motion": "transfer_player" if to_player else "transfer",
                                "destination_type": "player" if to_player else "territory",
                                "amount": amount}
        if to_player:
            return (f"({source[0] + 1}, {source[1] + 1}) 영토에서 플레이어에게 "
                    f"병력 {amount}명을 옮겨 출정 병력에 추가했습니다.")
        return (f"({source[0] + 1}, {source[1] + 1}) 영토에서 "
                f"({destination[0] + 1}, {destination[1] + 1}) 영토로 병력 {amount}명을 옮겼습니다.")

    def display(self):
        """현재 보드와 두 플레이어의 주요 수치를 출력한다."""
        symbols = {"land": "·", "base": "城", "fort": "★"}
        effects = {"안개": "안", "보급": "+", "전염병": "전"}
        print(f"\n차례 {self.turn}/{MAX_TURNS} · {PLAYER_NAMES[self.current_player]}")
        for r, row in enumerate(self.board):
            cells = []
            for c, tile in enumerate(row):
                symbol = effects.get(tile["effect"], symbols[tile["kind"]])
                for pid, player in self.players.items():
                    if player["position"] == (r, c):
                        symbol = "광" if pid == 1 else "칭"
                cells.append(f"{symbol:^3}")
            print("|" + "|".join(cells) + "|")
        for pid, player in self.players.items():
            lands, forts = self.territory_count(pid)
            print(f"{PLAYER_NAMES[pid]}: 병력 {player['troops']}명 · 영토 {lands}곳 · 거점 {forts}/3")

    def move(self, direction, march, dice_roll=None):
        """병력과 주사위 눈을 적용해 이동하고 도착 칸을 처리한다."""
        if self.winner is not None:
            return "게임이 이미 끝났습니다."
        self.last_deployment = None
        self.last_dice_roll = None
        self.last_player_movement = None
        self.last_board_events = []
        self.pending_ship = None
        self.last_ship_trip = None
        player_id = self.current_player
        player = self.players[player_id]
        if direction not in ("북", "남", "동", "서"):
            return "방향은 북, 남, 동, 서 중에서 골라야 합니다."
        if not isinstance(march, int) or march < 0 or march % 100 or march > player["troops"]:
            return "출정 병력은 보유 병력 안에서 0명부터 100명 단위로 정하세요."
        if player["skip"]:
            player["skip"] = False
            return "안개 때문에 이번 차례는 이동할 수 없습니다."

        dice = self.rng.randint(1, 6) if dice_roll is None else dice_roll
        if not isinstance(dice, int) or not 1 <= dice <= 6:
            return "주사위 눈은 1부터 6까지여야 합니다."
        self.last_dice_roll = dice
        dr, dc = {"북": (-1, 0), "남": (1, 0), "동": (0, 1), "서": (0, -1)}[direction]
        r, c = player["position"]
        destination = (r + dr * dice, c + dc * dice)
        if not (0 <= destination[0] < BOARD_SIZE and 0 <= destination[1] < BOARD_SIZE):
            self.last_board_events.append("보드 끝이라 이동할 수 없습니다!")
            return f"주사위 {dice} · 남은 칸보다 커서 이동하지 못했습니다."

        return self._resolve_arrival(destination, march, dice, direction)

    def move_to(self, destination, march):
        """테스트 모드에서 지정한 보드 칸으로 이동한다."""
        if self.winner is not None:
            return "게임이 이미 끝났습니다."
        self.last_deployment = None
        self.last_dice_roll = None
        self.last_player_movement = None
        self.last_board_events = []
        self.pending_ship = None
        self.last_ship_trip = None
        player_id = self.current_player
        player = self.players[player_id]
        if (not isinstance(destination, tuple) or len(destination) != 2
                or not all(isinstance(value, int) for value in destination)
                or not all(0 <= value < BOARD_SIZE for value in destination)):
            return "보드판 안의 도착 칸을 선택하세요."
        if destination == player["position"]:
            return "현재 위치와 다른 칸을 선택하세요."
        if not isinstance(march, int) or march < 0 or march % 100 or march > player["troops"]:
            return "출정 병력은 보유 병력 안에서 0명부터 100명 단위로 정하세요."
        if player["skip"]:
            player["skip"] = False
            return "안개 때문에 이번 차례는 이동할 수 없습니다."
        return self._resolve_arrival(destination, march, None, None)

    def _resolve_arrival(self, destination, march, dice, direction):
        """일반 이동과 테스트 이동이 공유하는 도착 칸 판정을 처리한다."""
        player_id = self.current_player
        player = self.players[player_id]
        r, c = player["position"]
        source = self.board[r][c]
        target = self.board[destination[0]][destination[1]]
        previous_owner = target["owner"]
        force = march
        if target["owner"] not in (0, player_id):
            defender_id = 3 - player_id
            defense = target["garrison"]
            if self.players[defender_id]["position"] == destination:
                defense += self.players[defender_id]["troops"]
            if force <= defense:
                self.last_board_events.append("수비 병력에게 막혔습니다!")
                prefix = f"주사위 {dice}" if dice is not None else "테스트 이동"
                return f"{prefix} · 수비 병력 {defense}명에게 막혔습니다."
            force -= defense
            target["garrison"] = 0
            self.players[defender_id]["troops"] = 0
            self.players[defender_id]["position"] = (0, 0) if defender_id == 1 else (6, 6)
            target["owner"] = player_id
        elif target["owner"] == player_id:
            force += target["garrison"]
            target["garrison"] = 0
        else:
            target["owner"] = player_id

        source["garrison"] += player["troops"] - march
        player["position"] = destination
        player["troops"] = force
        if dice is None:
            result = f"테스트 모드로 {destination[0] + 1}행 {destination[1] + 1}열에 이동했습니다."
        else:
            result = f"주사위 {dice} · {direction}으로 이동했습니다."
        effect = target["effect"]
        ship = self.ships.get(destination)
        if ship and ship["available"]:
            self.pending_ship = {"position": destination, "player_id": player_id}
            self.last_board_events.append(f"{PLAYER_NAMES[player_id]} 출항!")
        elif previous_owner != player_id:
            if target["kind"] == "fort":
                self.last_board_events.append(f"{PLAYER_NAMES[player_id]} 거점 점령!")
            elif target["kind"] == "base":
                self.last_board_events.append(f"{PLAYER_NAMES[player_id]} 본성 함락!")
            else:
                self.last_board_events.append(f"{PLAYER_NAMES[player_id]} 영토 점령!")
        if effect == "보급":
            player["troops"] += 100
            result += " 보급 +100명."
            self.last_board_events.append("보급품 획득!")
        elif effect == "전염병":
            player["troops"] = max(0, player["troops"] - 100)
            result += " 전염병 -100명."
            self.last_board_events.append("전염병 발발!")
        elif effect == "안개":
            player["skip"] = True
            result += " 안개에 갇혀 다음 차례를 쉽니다."
            self.last_board_events.append("안개 발동!")
        target["effect"] = None

        own_base = (0, 0) if player_id == 1 else (6, 6)
        if target["kind"] == "base" and destination != own_base:
            self.winner = player_id
            result += f" 적 본성을 함락해 {PLAYER_NAMES[player_id]} 승리!"
        _, forts = self.territory_count(player_id)
        if forts >= 2:
            self.winner = player_id
            result += f" 거점 2곳을 확보해 {PLAYER_NAMES[player_id]} 승리!"
        if self.winner == player_id:
            self.last_board_events.append(f"{PLAYER_NAMES[player_id]} 승리!")
        self.last_player_movement = {
            "player_id": player_id,
            "origin": (r, c),
            "destination": destination,
            "steps": abs(destination[0] - r) + abs(destination[1] - c),
            "march": march,
            "motion": "player",
        }
        return result

    def sail_to(self, destination):
        """배가 있는 칸에서 선택한 자기 영토나 빈 영토로 항해한다."""
        if self.pending_ship is None:
            return None, "항해할 배가 없습니다."
        if (not isinstance(destination, tuple) or len(destination) != 2
                or not all(isinstance(value, int) for value in destination)
                or not all(0 <= value < BOARD_SIZE for value in destination)):
            return None, "보드판 안의 도착 칸을 선택하세요."

        player_id = self.pending_ship["player_id"]
        origin = self.pending_ship["position"]
        active_ship_positions = {position for position, ship in self.ships.items()
                                 if ship["available"]}
        if destination == origin or destination in active_ship_positions:
            return None, "배가 있는 칸과 출발 칸은 도착지로 선택할 수 없습니다."
        if self.players[3 - player_id]["position"] == destination:
            return None, "상대가 있는 칸에는 항해해 들어갈 수 없습니다."
        target = self.board[destination[0]][destination[1]]
        if target["owner"] not in (0, player_id):
            return None, "적 영토에는 항해해 들어갈 수 없습니다."

        player = self.players[player_id]
        player["position"] = destination
        claimed = target["owner"] == 0
        if claimed:
            target["owner"] = player_id
        self.ships[origin]["available"] = False
        self.last_ship_trip = {
            "player_id": player_id,
            "origin": origin,
            "destination": destination,
        }
        self.pending_ship = None
        self.last_board_events = [f"{PLAYER_NAMES[player_id]} 입항!"]
        if claimed:
            self.last_board_events.append(f"{PLAYER_NAMES[player_id]} 영토 점령!")
        effect = target["effect"]
        if effect == "보급":
            player["troops"] += 100
            self.last_board_events.append("보급품 획득!")
        elif effect == "전염병":
            player["troops"] = max(0, player["troops"] - 100)
            self.last_board_events.append("전염병 발발!")
        elif effect == "안개":
            player["skip"] = True
            self.last_board_events.append("안개 발동!")
        target["effect"] = None
        _, forts = self.territory_count(player_id)
        if forts >= 2:
            self.winner = player_id
            self.last_board_events.append(f"{PLAYER_NAMES[player_id]} 승리!")
        self.last_player_movement = None
        return self.last_ship_trip, "항해를 마쳤습니다."

    def advance_turn(self):
        """차례를 넘기고 다음 플레이어의 본성·거점 수입을 지급한다."""
        if self.winner is not None:
            return
        if self.turn >= MAX_TURNS:
            lands1, _ = self.territory_count(1)
            lands2, _ = self.territory_count(2)
            if lands1 != lands2:
                self.winner = 1 if lands1 > lands2 else 2
            else:
                troops1 = self.players[1]["troops"]
                troops2 = self.players[2]["troops"]
                self.winner = 1 if troops1 > troops2 else 2 if troops2 > troops1 else 0
            return
        self.turn += 1
        self.current_player = 3 - self.current_player
        player_id = self.current_player
        if player_id == 2 and self.turn == 2:
            return
        income = sum(100 for row in self.board for tile in row
                     if tile["owner"] == player_id and tile["kind"] in ("base", "fort"))
        self.players[player_id]["troops"] += income

    def run(self):
        """터미널에서 두 사람이 번갈아 진행하는 게임을 실행한다."""
        print("운론천하 — 주사위로 펼치는 천하통일")
        while self.winner is None:
            self.display()
            player = self.players[self.current_player]
            if player["skip"]:
                player["skip"] = False
                print("안개 때문에 이번 차례는 쉽니다.")
                self.advance_turn()
                continue
            while player["troops"] >= 100:
                deploy_choice = input("방향 선택 전에 병력을 영토에 배치할까요? (y/n): ").strip().lower()
                if deploy_choice != "y":
                    break
                try:
                    row = int(input("배치할 영토 행 (1~7): ")) - 1
                    column = int(input("배치할 영토 열 (1~7): ")) - 1
                    amount = int(input(f"배치 병력 (100~{player['troops']}, 100명 단위): "))
                except ValueError:
                    print("행, 열, 병력은 숫자로 입력하세요.")
                    continue
                print(self.deploy((row, column), amount))
            while True:
                direction = input("이동 방향 (북/남/동/서): ").strip()
                if direction in ("북", "남", "동", "서"):
                    break
                print("북, 남, 동, 서 중 하나를 입력하세요.")
            while True:
                try:
                    march = int(input(f"출정 병력 (0~{player['troops']}, 100명 단위): "))
                except ValueError:
                    print("병력은 숫자로 입력하세요.")
                    continue
                if 0 <= march <= player["troops"] and march % 100 == 0:
                    break
                print("보유 병력 범위 안에서 0명부터 100명 단위로 입력하세요.")
            print(self.move(direction, march))
            self.advance_turn()
        self.display()
        if self.winner == 0:
            print(f"{MAX_TURNS}차례 종료 · 영토와 병력 수가 같아 무승부입니다.")
        else:
            print(f"{PLAYER_NAMES[self.winner]} 승리! 천하를 통일했습니다.")


class GameWindow:
    """Tkinter 보드와 두 플레이어의 조작 패널을 만든다."""

    def __init__(self, root):
        self.root = root
        self.game = UnRonCheonHa()
        self.music_enabled = True
        self.music_setting_var = tk.BooleanVar(value=True)
        self.music_scene = "menu"
        self.root.title("운론천하")
        self.root.configure(bg="#172233")
        self.root.resizable(False, False)
        self.root.geometry("1320x650")
        self.game_frame = tk.Frame(self.root, bg="#172233")
        self.game_frame.place_forget()
        self.board_top = 92
        self.direction = tk.StringVar(value="동")
        self.march = tk.IntVar(value=0)
        self.deploy_amount = tk.IntVar(value=100)
        self.deployments_this_turn = 0
        self.selected_tile = None
        self.selected_source_tile = None
        self.transfer_to_player = False
        self.transfer_mode = False
        self.deploy_to_march = False
        self.deployment_locked = False
        self.animation_running = False
        self.test_mode = False
        self.animations_enabled = True
        self.animation_setting_var = tk.BooleanVar(value=True)
        self.animated_player_movement = None
        self.ship_destination_mode = False
        self.animated_ship_trip = None
        self.animation_after_id = None
        self.board_popup_message = None
        self.board_popup_after_id = None
        self.hidden_garrison = None
        self.dice_value = None
        self.dice_frames = self.load_dice_frames()
        self.board_image = tk.PhotoImage(file=str(Path(__file__).with_name("board.png"))).subsample(4, 4)
        self.player_sprites = {
            1: tk.PhotoImage(file=str(Path(__file__).with_name("player_token.png"))).subsample(12, 12),
            2: tk.PhotoImage(file=str(Path(__file__).with_name("enemy_token.png"))).subsample(12, 12),
        }
        self.ship_passenger_sprites = {
            pid: sprite.subsample(2, 2) for pid, sprite in self.player_sprites.items()
        }
        self.soldier_sprites = {
            1: tk.PhotoImage(file=str(Path(__file__).with_name("soldier_red.png"))).subsample(10, 10),
            2: tk.PhotoImage(file=str(Path(__file__).with_name("soldier_blue.png"))).subsample(10, 10),
        }
        self.board_tile_sprites = self.load_board_tile_sprites()
        self.ship_frames = self.load_ship_frames()
        (self.player_walk_sprites, self.soldier_walk_sprites) = self.load_walk_cycle_frames()
        self.canvas = tk.Canvas(self.game_frame, width=525, height=525 + self.board_top,
                                highlightthickness=0)
        self.canvas.grid(row=0, column=0, rowspan=10, padx=18, pady=18)
        self.canvas.bind("<Button-1>", self.on_board_click)
        panel = tk.Frame(self.game_frame, bg="#202e43", padx=18, pady=16)
        panel.grid(row=0, column=1, sticky="n", padx=(0, 18), pady=18)
        self.turn_label = tk.Label(panel, text="", font=(GAMEPLAY_FONT, 16, "bold"), bg="#202e43", fg="#f5d58a")
        self.turn_label.pack(anchor="w")
        self.status_label = tk.Label(panel, text="", wraplength=245, justify="left", font=(GAMEPLAY_FONT, 10), bg="#202e43", fg="white", height=3)
        self.status_label.pack(anchor="w", pady=(4, 12))
        self.stats = {}
        for pid in (1, 2):
            self.stats[pid] = tk.Label(panel, text="", justify="left", font=(GAMEPLAY_FONT, 10, "bold"), bg="#2b3c53", fg="white", padx=9, pady=8)
            self.stats[pid].pack(fill="x", pady=4)
        tk.Label(panel, text="출정 병력 (100명 단위)", font=(GAMEPLAY_FONT, 10, "bold"), bg="#202e43", fg="white").pack(anchor="w", pady=(13, 4))
        self.march_spin = tk.Spinbox(panel, from_=100, to=800, increment=100, textvariable=self.march, width=8, font=(GAMEPLAY_FONT, 11))
        self.march_spin.config(from_=0)
        self.march_spin.pack(anchor="w")
        tk.Label(panel, text="방향 선택 전 병력 배치", font=(GAMEPLAY_FONT, 10, "bold"), bg="#202e43", fg="#f5d58a").pack(anchor="w", pady=(12, 4))
        self.deploy_hint = tk.Label(panel, text="보드에서 자신의 영토를 클릭하세요.", wraplength=245, justify="left", font=(GAMEPLAY_FONT, 9), bg="#202e43", fg="#afbdd0")
        self.deploy_hint.pack(anchor="w", pady=(0, 4))
        self.deploy_spin = tk.Spinbox(panel, from_=100, to=800, increment=100, textvariable=self.deploy_amount, width=8, font=(GAMEPLAY_FONT, 11))
        self.deploy_spin.pack(anchor="w")
        self.deploy_button = tk.Button(panel, text="선택한 영토에 병력 배치", command=self.on_deploy,
                                       font=(GAMEPLAY_FONT, 10, "bold"), bg="#344963", fg="white", relief="flat", pady=6)
        self.deploy_button.pack(fill="x", pady=(5, 3))
        self.transfer_button = tk.Button(panel, text="영토 간 병력 이동", command=self.toggle_transfer_mode,
                                         font=(GAMEPLAY_FONT, 10, "bold"), bg="#496078", fg="white", relief="flat", pady=6)
        self.transfer_button.pack(fill="x", pady=(0, 4))
        self.finish_deployment_button = tk.Button(panel, text="배치 완료 · 방향 선택", command=self.finish_deployment,
                                                  font=(GAMEPLAY_FONT, 10, "bold"), bg="#247d77", fg="white", relief="flat", pady=6)
        self.finish_deployment_button.pack(fill="x", pady=(0, 4))
        tk.Label(panel, text="이동 방향", font=(GAMEPLAY_FONT, 10, "bold"), bg="#202e43", fg="white").pack(anchor="w", pady=(12, 4))
        self.direction_buttons = []
        for direction in ("북", "동", "남", "서"):
            button = tk.Radiobutton(panel, text=direction, variable=self.direction, value=direction, indicatoron=False, font=(GAMEPLAY_FONT, 10, "bold"),
                           width=6, pady=4, bg="#344963", fg="white", selectcolor="#247d77",
                           activebackground="#247d77", activeforeground="white")
            button.pack(side="left", padx=2)
            self.direction_buttons.append(button)
        self.move_button = tk.Button(panel, text="주사위 굴리고 이동", command=self.on_move,
                                     font=(GAMEPLAY_FONT, 11, "bold"), bg="#d9ae55", fg="#172233",
                                     relief="flat", pady=9, cursor="hand2")
        self.move_button.pack(fill="x", pady=(16, 10))
        self.surrender_button = tk.Button(panel, text=f"{PLAYER_NAMES[1]} 항복", command=self.surrender,
                                          font=(GAMEPLAY_FONT, 10, "bold"), bg="#934d4b",
                                          fg="white", activebackground="#b85d58",
                                          relief="flat", pady=6)
        self.surrender_button.pack(fill="x", pady=(15, 0))
        self.test_button = tk.Button(panel, text="테스트 모드 시작", command=self.toggle_test_mode,
                                     font=(GAMEPLAY_FONT, 10, "bold"), bg="#496078",
                                     fg="white", relief="flat", pady=6)
        self.test_button.pack(fill="x", pady=(5, 0))
        garrison_panel = tk.Frame(self.game_frame, bg="#202e43", padx=14, pady=16)
        garrison_panel.grid(row=0, column=2, sticky="n", padx=(0, 18), pady=18)
        tk.Label(garrison_panel, text="영토별 주둔 병력", font=(GAMEPLAY_FONT, 14, "bold"),
                 bg="#202e43", fg="#f5d58a").pack(anchor="w")
        tk.Label(garrison_panel, text="각 진영이 보유한 영토와 배치 병력",
                 font=(GAMEPLAY_FONT, 9), bg="#202e43", fg="#afbdd0").pack(anchor="w", pady=(3, 8))
        garrison_table = tk.Frame(garrison_panel, bg="#202e43")
        garrison_table.pack(fill="both", expand=True)
        game_tree_style = ttk.Style(self.root)
        game_tree_style.configure("Game.Treeview", font=(GAMEPLAY_FONT, 9), rowheight=25)
        game_tree_style.configure("Game.Treeview.Heading", font=(GAMEPLAY_FONT, 9, "bold"))
        self.garrison_tree = ttk.Treeview(garrison_table, columns=("territory", "troops", "total"),
                                          show="tree headings", height=22, style="Game.Treeview")
        self.garrison_tree.heading("#0", text="진영")
        self.garrison_tree.heading("territory", text="영토")
        self.garrison_tree.heading("troops", text="병사 수")
        self.garrison_tree.heading("total", text="총 병력")
        self.garrison_tree.column("#0", width=105, minwidth=95, stretch=False, anchor="center")
        self.garrison_tree.column("territory", width=145, minwidth=120, stretch=True)
        self.garrison_tree.column("troops", width=70, minwidth=65, stretch=False, anchor="e")
        self.garrison_tree.column("total", width=70, minwidth=65, stretch=False, anchor="e")
        garrison_scroll = ttk.Scrollbar(garrison_table, orient="vertical", command=self.garrison_tree.yview)
        self.garrison_tree.configure(yscrollcommand=garrison_scroll.set)
        self.garrison_tree.pack(side="left", fill="both", expand=True)
        garrison_scroll.pack(side="right", fill="y")
        self.garrison_tree.tag_configure("player1", foreground="#147d73")
        self.garrison_tree.tag_configure("player2", foreground="#b74e43")
        self.garrison_tree.bind("<<TreeviewSelect>>", self.on_garrison_select)
        self.deploy_amount.trace_add("write", self.on_deploy_amount_change)
        self.render()
        self.root.update_idletasks()
        self.window_width = max(1320, self.game_frame.winfo_reqwidth())
        self.window_height = max(650, self.game_frame.winfo_reqheight())
        self.root.geometry(f"{self.window_width}x{self.window_height}")
        self.build_start_screen()
        self.install_keyboard_controls()
        self.root.protocol("WM_DELETE_WINDOW", self.close_game)
        self.play_background_music("menu")

    def install_keyboard_controls(self):
        """모든 화면 위젯에서 플레이어별 키 입력을 먼저 처리한다."""
        self.hotkey_tag = "UnRonCheonHaControls"
        self.root.bind_class(self.hotkey_tag, "<KeyPress>", self.on_key_press)

        def attach_hotkey_tag(widget):
            tags = widget.bindtags()
            if self.hotkey_tag not in tags:
                widget.bindtags((self.hotkey_tag, *tags))
            for child in widget.winfo_children():
                attach_hotkey_tag(child)

        attach_hotkey_tag(self.root)

    def on_key_press(self, event):
        """현재 차례 플레이어의 키보드 조작을 실행한다."""
        if not self.game_frame.winfo_ismapped():
            return None
        key = event.keysym if event.keysym in ("Up", "Down", "Left", "Right", "Return", "BackSpace") else event.keysym.lower()
        selected_player = None
        action = None
        for player_id, bindings in PLAYER_KEY_BINDINGS.items():
            if key in bindings:
                selected_player = player_id
                action = bindings[key]
                break
        if action is None:
            return None
        if self.animation_running or self.game.winner is not None:
            return "break"

        command = action[0]
        if command == "surrender":
            self.surrender(selected_player)
            return "break"
        if selected_player != self.game.current_player:
            return "break"
        if command == "direction":
            self.direction.set(action[1])
        elif command == "move":
            self.on_move()
        elif command == "deploy":
            self.on_deploy()
        elif command == "transfer":
            self.toggle_transfer_mode()
        elif command == "finish_deployment":
            self.finish_deployment()
        return "break"

    def load_board_tile_sprites(self):
        """보드 칸에 쓸 영지·거점·기믹 스프라이트 시트의 첫 프레임을 읽는다."""
        files = {
            "base": ("영지.png", 5),
            "fort": ("거점.png", 5),
            "보급": ("보급.png", 6),
            "전염병": ("전염병.png", 6),
            "안개": ("안개.png", 11),
        }
        sprites = {}
        for name, (filename, scale) in files.items():
            sheet = tk.PhotoImage(file=str(Path(__file__).with_name(filename)))
            frame = tk.PhotoImage(width=256, height=256)
            self.root.tk.call(
                str(frame), "copy", str(sheet), "-from", 0, 0, 256, 256, "-to", 0, 0)
            sprites[name] = frame.subsample(scale, scale)
        return sprites

    def load_ship_frames(self):
        """배 스프라이트 시트에서 네 방향의 항해 프레임을 읽는다."""
        sheet = tk.PhotoImage(file=str(Path(__file__).with_name("배.png")))
        if sheet.width() != 1024 or sheet.height() != 1024:
            raise ValueError("배 스프라이트 시트는 4×4 프레임이어야 합니다.")
        directions = {}
        for row in range(4):
            frames = []
            for column in range(4):
                frame = tk.PhotoImage(width=256, height=256)
                self.root.tk.call(
                    str(frame), "copy", str(sheet), "-from",
                    column * 256, row * 256, (column + 1) * 256, (row + 1) * 256,
                    "-to", 0, 0,
                )
                frames.append(frame.subsample(4, 4))
            directions[row] = frames
        return directions

    def load_walk_cycle_frames(self):
        """걷기 스프라이트 시트에서 플레이어와 병사 프레임을 나눈다."""
        self.walk_cycle_sheet = tk.PhotoImage(file=str(Path(__file__).with_name("walk_cycle.png")))

        def frames_for_row(row, count):
            frames = []
            for column in range(count):
                frame = tk.PhotoImage(width=64, height=80)
                self.root.tk.call(
                    str(frame), "copy", str(self.walk_cycle_sheet),
                    "-from", column * 64, row * 80,
                    (column + 1) * 64, (row + 1) * 80,
                    "-to", 0, 0,
                )
                frames.append(frame.subsample(2, 2))
            return frames

        return (
            {1: frames_for_row(0, 5), 2: frames_for_row(1, 5)},
            {
                1: {
                    "east": frames_for_row(2, 5), "west": frames_for_row(4, 5),
                    "south": frames_for_row(6, 5), "north": frames_for_row(8, 5),
                },
                2: {
                    "east": frames_for_row(3, 5), "west": frames_for_row(5, 5),
                    "south": frames_for_row(7, 5), "north": frames_for_row(9, 5),
                },
            },
        )

    def build_start_screen(self):
        """밝은 첫 화면에 게임 제목과 마주 보는 플레이어를 배치한다."""
        background = "#f3ecd9"
        self.start_frame = tk.Frame(self.root, bg=background)
        self.start_frame.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.start_canvas = tk.Canvas(self.start_frame, width=self.window_width, height=self.window_height,
                                      bg=background, highlightthickness=0)
        self.start_canvas.pack(fill="both", expand=True)
        canvas = self.start_canvas
        center_x = self.window_width / 2
        center_y = self.window_height / 2

        for x in range(0, self.window_width, 66):
            canvas.create_line(x, 0, x, self.window_height, fill="#e7ddc8", width=1)
        for y in range(0, self.window_height, 66):
            canvas.create_line(0, y, self.window_width, y, fill="#e7ddc8", width=1)
        canvas.create_rectangle(80, 95, self.window_width - 80, self.window_height - 95,
                                outline="#b99d69", width=2)
        canvas.create_rectangle(92, 107, self.window_width - 92, self.window_height - 107,
                                outline="#d9ccb2", width=1)
        for x, y in ((175, 175), (self.window_width - 175, 165),
                     (220, self.window_height - 155),
                     (self.window_width - 230, self.window_height - 170),
                     (center_x, center_y - 120)):
            canvas.create_text(x, y, text="✦", fill="#b48b45", font=("맑은 고딕", 16, "bold"))

        canvas.create_text(center_x + 3, center_y - 210, text="운 론 천 하", fill="#c6a35f",
                           font=("궁서체", 54, "bold"))
        canvas.create_text(center_x, center_y - 216, text="운 론 천 하", fill="#26364b",
                           font=("궁서체", 54, "bold"))
        canvas.create_line(center_x - 240, center_y - 160, center_x + 240, center_y - 160,
                           fill="#b48b45", width=2)
        canvas.create_text(center_x, center_y - 130, text="영토를 넓히고, 천하를 차지하라",
                           fill="#75664c", font=("궁서체", 17))

        self.start_player_images = (
            tk.PhotoImage(file=str(Path(__file__).with_name("start_player1.png"))),
            tk.PhotoImage(file=str(Path(__file__).with_name("start_player2.png"))),
        )
        player1_x = center_x - 275
        player2_x = center_x + 275
        canvas.create_text(player1_x, center_y - 100, text=PLAYER_NAMES[1], fill="#9b4437",
                           font=("맑은 고딕", 12, "bold"))
        canvas.create_text(player2_x, center_y - 100, text=PLAYER_NAMES[2], fill="#315b85",
                           font=("맑은 고딕", 12, "bold"))
        canvas.create_image(player1_x, center_y + 48, image=self.start_player_images[0])
        canvas.create_image(player2_x, center_y + 48, image=self.start_player_images[1])

        play_button = tk.Button(self.start_frame, text="시작", command=self.start_game,
                                font=("맑은 고딕", 20, "bold"), bg="#d9ae55",
                                fg="#172233", activebackground="#f0c96f",
                                activeforeground="#172233", relief="flat", cursor="hand2")
        canvas.create_window(center_x, center_y + 50, window=play_button, width=250, height=66)
        settings_button = tk.Button(self.start_frame, text="⚙ 설정", command=self.open_settings,
                                    font=("맑은 고딕", 11, "bold"), bg="#334b4a",
                                    fg="#fff4d9", activebackground="#46615f",
                                    activeforeground="white", relief="flat", cursor="hand2")
        canvas.create_window(self.window_width - 145, 43, window=settings_button, width=118, height=38)
        rules_button = tk.Button(self.start_frame, text="게임 규칙", command=self.open_rules,
                                 font=("맑은 고딕", 11, "bold"), bg="#334b4a",
                                 fg="#fff4d9", activebackground="#46615f",
                                 activeforeground="white", relief="flat", cursor="hand2")
        canvas.create_window(self.window_width - 145, 91, window=rules_button, width=118, height=38)

    def open_settings(self):
        """병사 이동 애니메이션 설정 창을 연다."""
        dialog = tk.Toplevel(self.root)
        dialog.title("운론천하 설정")
        dialog.configure(bg="#202e43")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.geometry("380x265")
        tk.Label(dialog, text="게임 설정", font=("맑은 고딕", 18, "bold"),
                 bg="#202e43", fg="#f5d58a").pack(anchor="w", padx=24, pady=(22, 12))
        tk.Checkbutton(dialog, text="병사 이동 애니메이션 사용",
                       variable=self.animation_setting_var, command=self.apply_settings,
                       font=("맑은 고딕", 11), bg="#202e43", fg="white",
                       activebackground="#202e43", activeforeground="white",
                       selectcolor="#344963").pack(anchor="w", padx=24)
        tk.Checkbutton(dialog, text="배경 음악 재생",
                       variable=self.music_setting_var, command=self.apply_music_setting,
                       font=("맑은 고딕", 11), bg="#202e43", fg="white",
                       activebackground="#202e43", activeforeground="white",
                       selectcolor="#344963").pack(anchor="w", padx=24, pady=(5, 0))
        tk.Label(dialog, text="끄면 병력 배치와 이동 애니메이션을 생략합니다.",
                 font=("맑은 고딕", 9), bg="#202e43", fg="#afbdd0").pack(anchor="w", padx=24, pady=(8, 20))
        tk.Button(dialog, text="닫기", command=dialog.destroy,
                  font=("맑은 고딕", 10, "bold"), bg="#344963", fg="white",
                  relief="flat", padx=18, pady=5).pack(anchor="e", padx=24)

    def open_rules(self):
        """게임의 기본 진행과 승리 조건을 안내한다."""
        dialog = tk.Toplevel(self.root)
        dialog.title("운론천하 게임 규칙")
        dialog.configure(bg="#202e43")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.geometry("600x790")
        tk.Label(dialog, text="게임 규칙", font=("맑은 고딕", 20, "bold"),
                 bg="#202e43", fg="#f5d58a").pack(anchor="w", padx=24, pady=(20, 10))
        rules = (
            f"1. {PLAYER_NAMES[1]}과 {PLAYER_NAMES[2]}은 각자 본성에서 시작합니다. "
            f"첫 병력은 {PLAYER_NAMES[1]} 700명, {PLAYER_NAMES[2]} 800명입니다.\n\n"
            "2. 방향을 정하기 전에 예비 병력을 자기 영토에 배치하거나 플레이어와 함께 출정할 병력을 정할 수 있습니다. "
            "이미 영토에 배치한 병력은 다른 자기 영토나 플레이어의 출정 병력으로 이동할 수 있습니다.\n\n"
            "3. 북·남·동·서 중 한 방향을 고르면 주사위 눈만큼 이동합니다. 보드 밖으로 나가는 이동은 실패합니다.\n\n"
            "4. 빈 영토에 도착하면 차지합니다. 적 영토는 출정 병력이 수비 병력보다 많아야 차지할 수 있으며, "
            "수비 중인 플레이어의 병력도 방어에 포함됩니다.\n\n"
            "5. 적 본성을 차지하거나 거점 2곳을 확보하면 즉시 승리합니다. 본성과 거점은 차례마다 병력 100명을 보급합니다.\n\n"
            "6. 40턴까지 승부가 나지 않으면 영토가 더 많은 플레이어가 승리합니다. 영토 수가 같으면 남은 병력을 비교하며, "
            "병력도 같으면 무승부입니다.\n\n"
            "7. 특수 칸 효과: 보급은 병력 100명을 더하고, 전염병은 100명을 줄이며, 안개는 다음 차례를 쉽니다.\n\n"
            "8. 대항해시대 칸: 보드는 배 2척이 놓일 칸으로 시작합니다. 배에 도착하면 출항하고, "
            "보드판의 빈 영토나 자신의 영토를 선택해 항해합니다. 입항하면 배는 사라지며, 사용한 배 칸은 "
            "다시 도착해도 항해할 수 없습니다."
        )
        tk.Message(dialog, text=rules, width=550, justify="left",
                   font=("맑은 고딕", 10), bg="#202e43", fg="white").pack(
                       fill="x", padx=24, pady=(0, 8))
        tk.Label(dialog, text="키보드 조작", font=("맑은 고딕", 15, "bold"),
                 bg="#202e43", fg="#f5d58a").pack(anchor="w", padx=24, pady=(6, 5))
        controls = f"""{PLAYER_NAMES[1]} (WASD): 이동 방향 W/A/S/D · 주사위와 이동 Space
병력 배치 Q · 영토 간 병력 이동 E · 배치 완료 F · 항복 R

{PLAYER_NAMES[2]} (방향키): 이동 방향 ↑/←/↓/→ · 주사위와 이동 Enter
병력 배치 O · 영토 간 병력 이동 P · 배치 완료 I · 항복 X

배치할 영토는 오른쪽 목록에서 선택하고, 병력 수는 입력 칸에서 조절하세요.
영토 간 병력 이동은 출발지와 도착지를 선택한 뒤 배치 키를 누르면 됩니다."""
        tk.Label(dialog, text=controls, justify="left", anchor="w", wraplength=550,
                 font=("맑은 고딕", 10), bg="#2b3c53", fg="white", padx=12, pady=10).pack(
                     fill="x", padx=24, pady=(0, 12))
        tk.Button(dialog, text="닫기", command=dialog.destroy,
                  font=("맑은 고딕", 10, "bold"), bg="#344963", fg="white",
                  relief="flat", padx=18, pady=5).pack(anchor="e", padx=24, pady=(0, 18))

    def apply_settings(self):
        """설정 화면의 선택을 게임 옵션에 반영한다."""
        self.animations_enabled = self.animation_setting_var.get()

    def apply_music_setting(self):
        """설정에서 배경 음악 재생을 켜거나 끈다."""
        self.music_enabled = self.music_setting_var.get()
        if self.music_enabled:
            self.play_background_music(self.music_scene)
        else:
            self.stop_background_music()

    def stop_background_music(self):
        """현재 반복 재생 중인 배경 음악을 멈춘다."""
        if winsound is not None:
            try:
                winsound.PlaySound(None, getattr(winsound, "SND_PURGE", 0))
            except RuntimeError:
                pass

    def play_background_music(self, scene):
        """화면 종류에 맞는 배경 음악을 반복 재생한다."""
        self.music_scene = scene
        if not self.music_enabled or winsound is None:
            return
        tracks = {"menu": "menu_theme.wav", "game": "game_theme.wav"}
        filename = tracks.get(scene)
        if filename is None:
            return
        self.stop_background_music()
        track_path = Path(__file__).with_name(filename)
        flags = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP
        try:
            winsound.PlaySound(str(track_path), flags)
        except RuntimeError:
            pass

    def close_game(self):
        """창을 닫기 전에 배경 음악을 정지한다."""
        self.stop_background_music()
        self.root.destroy()

    def start_game(self):
        """시작 화면을 닫고 보드 화면을 보여준다."""
        self.start_frame.place_forget()
        self.game_frame.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.play_background_music("game")
        self.render()

    def on_move(self):
        """주사위를 굴린 뒤 플레이어와 동행 병력을 이동시킨다."""
        if self.animation_running:
            return
        game = self.game
        player = game.players[game.current_player]
        if self.test_mode and not player["skip"]:
            game.last_message = (
                "병력 배치 완료를 누른 뒤 이동할 보드 칸을 클릭하세요."
                if not self.deployment_locked else
                "테스트 모드에서는 이동할 보드 칸을 클릭하세요."
            )
            self.render()
            return
        if not player["skip"] and not self.deployment_locked:
            game.last_message = "먼저 병력을 배치하거나 배치 완료를 누른 뒤 방향을 선택하세요."
            self.render()
            return
        if player["skip"]:
            player["skip"] = False
            game.last_message = "안개 때문에 이번 차례는 쉽니다."
            self.complete_turn()
            return
        try:
            march = int(self.march.get())
        except (ValueError, tk.TclError):
            game.last_message = "출정 병력을 100명 단위로 입력하세요."
            self.render()
            return
        direction = self.direction.get()
        if direction not in ("북", "남", "동", "서"):
            game.last_message = "방향은 북, 남, 동, 서 중에서 골라야 합니다."
            self.render()
            return
        if march < 0 or march % 100 or march > player["troops"]:
            game.last_message = "출정 병력은 보유 병력 안에서 0명부터 100명 단위로 정하세요."
            self.render()
            return
        self.animation_running = True
        self.dice_value = None
        dice_roll = game.rng.randint(1, 6)
        game.last_message = "주사위를 굴립니다..."
        self.render()
        self.animate_dice_roll(lambda: self.resolve_dice_move(direction, march, dice_roll))

    def resolve_dice_move(self, direction, march, dice_roll):
        """미리 정한 주사위 눈과 같은 값으로 이동 결과를 계산한다."""
        result = self.game.move(direction, march, dice_roll)
        self.game.last_message = result
        movement = self.game.last_player_movement
        self.animated_player_movement = movement
        self.dice_value = self.game.last_dice_roll
        if self.dice_value is None:
            self.animation_running = False
            self.render()
            return
        self.render()
        self.animation_after_id = self.root.after(
            550, lambda: self.finish_dice_display(movement))

    def finish_dice_display(self, movement):
        """주사위 결과를 잠시 보여 준 뒤 이동 애니메이션을 시작한다."""
        self.animation_after_id = None
        self.dice_value = None
        self.render()
        if movement:
            self.animate_player(movement, lambda: self.finish_player_movement(movement))
            return
        self.complete_turn()

    def finish_player_movement(self, movement):
        """플레이어가 도착한 뒤 출정 병사를 움직이고 차례를 마친다."""
        self.animated_player_movement = None
        self.render()
        if self.game.pending_ship:
            if movement["march"] > 0:
                self.animate_soldier(movement, self.begin_ship_destination_selection)
            else:
                self.begin_ship_destination_selection()
            return
        if movement["march"] > 0:
            self.animate_soldier(movement, self.complete_turn)
            return
        self.complete_turn()

    def begin_ship_destination_selection(self):
        """출항 문구를 보여 주고 보드에서 항해 목적지를 고르게 한다."""
        self.ship_destination_mode = True
        self.render()
        events = self.game.last_board_events
        self.game.last_board_events = []
        self.show_board_popup(events)
        self.game.last_message = "빛나는 테두리의 빈 영토나 자신의 영토를 눌러 목적지를 정하세요."
        self.status_label.config(text=self.game.last_message)

    def animate_ship(self, trip, on_complete):
        """배에 탄 플레이어를 스프라이트 시트 애니메이션으로 목적지까지 옮긴다."""
        origin_row, origin_column = trip["origin"]
        target_row, target_column = trip["destination"]
        cell, margin = 72.15, 10.5
        start_x = margin + origin_column * cell + cell / 2
        start_y = self.board_top + margin + origin_row * cell + cell / 2
        end_x = margin + target_column * cell + cell / 2
        end_y = self.board_top + margin + target_row * cell + cell / 2
        delta_column = target_column - origin_column
        delta_row = target_row - origin_row
        if abs(delta_column) >= abs(delta_row):
            direction_row = 1 if delta_column >= 0 else 2
        else:
            direction_row = 0 if delta_row < 0 else 3
        frames = self.ship_frames[direction_row]
        boat_id = self.canvas.create_image(
            start_x, start_y, image=frames[0], anchor="center", tags=("moving_ship",))
        passenger_id = self.canvas.create_image(
            start_x - 18, start_y + 16,
            image=self.ship_passenger_sprites[trip["player_id"]],
            anchor="center", tags=("ship_passenger",))
        self.canvas.tag_raise(boat_id)
        self.canvas.tag_raise(passenger_id)
        frame_count, frame_delay = 48, 40
        frame = 0

        def advance_frame():
            nonlocal frame
            if not self.root.winfo_exists():
                return
            progress = frame / frame_count
            eased = progress * progress * (3 - 2 * progress)
            x = start_x + (end_x - start_x) * eased
            y = start_y + (end_y - start_y) * eased
            self.canvas.coords(boat_id, x, y)
            self.canvas.itemconfigure(boat_id, image=frames[(frame // 6) % len(frames)])
            if progress < 0.18:
                board_progress = progress / 0.18
                passenger_x = start_x - 18 + 18 * board_progress
                passenger_y = start_y + 16 - 12 * board_progress
            elif progress > 0.84:
                board_progress = (progress - 0.84) / 0.16
                passenger_x = end_x - 18 * board_progress
                passenger_y = end_y + 4 + 12 * board_progress
            else:
                passenger_x, passenger_y = x, y + 4
            self.canvas.coords(passenger_id, passenger_x, passenger_y)
            if frame < frame_count:
                frame += 1
                self.animation_after_id = self.root.after(frame_delay, advance_frame)
                return
            self.canvas.delete(boat_id, passenger_id)
            self.animation_after_id = None
            self.animated_ship_trip = None
            on_complete()

        advance_frame()

    def finish_ship_voyage(self):
        """입항 애니메이션이 끝나면 차례를 마친다."""
        self.complete_turn()

    def animate_soldier(self, movement, on_complete):
        """병력 배치 경로를 따라 병사 스프라이트를 움직인다."""
        if not self.animations_enabled:
            on_complete()
            return
        cell, margin = 72.15, 10.5
        origin_row, origin_column = movement["origin"]
        target_row, target_column = movement["destination"]
        if movement.get("motion") == "player":
            start_x = margin + origin_column * cell + 18
            start_y = self.board_top + margin + origin_row * cell + 52
        else:
            start_x = margin + origin_column * cell + 54
            start_y = self.board_top + margin + origin_row * cell + 54
        end_x = margin + target_column * cell + 54
        end_y = self.board_top + margin + target_row * cell + 54
        if movement["origin"] == movement["destination"]:
            start_x -= cell * 0.25
            start_y += cell * 0.2
        soldier_id = self.canvas.create_image(start_x, start_y,
                                              image=self.soldier_sprites[movement["player_id"]],
                                              anchor="center", tags=("moving_soldier",))
        self.canvas.tag_raise(soldier_id)
        self.canvas.update_idletasks()
        delta_row = target_row - origin_row
        delta_column = target_column - origin_column
        if abs(delta_column) >= abs(delta_row) and delta_column != 0:
            direction = "east" if delta_column > 0 else "west"
        else:
            direction = "south" if delta_row > 0 else "north"
        walk_frames = self.soldier_walk_sprites[movement["player_id"]][direction]
        frame_count = max(20, movement["steps"] * 16)
        frame_delay = 45
        frame = 0

        def advance_frame():
            nonlocal frame
            if not self.root.winfo_exists():
                return
            progress = min(frame / frame_count, 1.0)
            eased = progress * progress * (3 - 2 * progress)
            x = start_x + (end_x - start_x) * eased
            y = start_y + (end_y - start_y) * eased
            self.canvas.coords(soldier_id, x, y)
            if frame % 3 == 0:
                self.canvas.itemconfigure(soldier_id, image=walk_frames[(frame // 3) % len(walk_frames)])
            if frame < frame_count:
                frame += 1
                self.animation_after_id = self.root.after(frame_delay, advance_frame)
                return
            self.canvas.delete(soldier_id)
            self.animation_after_id = None
            on_complete()

        advance_frame()

    def animate_player(self, movement, on_complete):
        """플레이어 스프라이트를 이전 칸에서 도착 칸까지 이동시킨다."""
        if not self.animations_enabled:
            on_complete()
            return
        cell, margin = 72.15, 10.5
        origin_row, origin_column = movement["origin"]
        target_row, target_column = movement["destination"]
        start_x = margin + origin_column * cell + 18
        start_y = self.board_top + margin + origin_row * cell + 52
        end_x = margin + target_column * cell + 18
        end_y = self.board_top + margin + target_row * cell + 52
        walk_frames = self.player_walk_sprites[movement["player_id"]]
        player_id = self.canvas.create_image(
            start_x, start_y, image=walk_frames[0],
            anchor="center", tags=("moving_player",))
        self.canvas.tag_raise(player_id)
        self.canvas.update_idletasks()
        frame_count = max(20, movement["steps"] * 16)
        frame_delay = 45
        frame = 0

        def advance_frame():
            nonlocal frame
            if not self.root.winfo_exists():
                return
            progress = min(frame / frame_count, 1.0)
            eased = progress * progress * (3 - 2 * progress)
            x = start_x + (end_x - start_x) * eased
            y = start_y + (end_y - start_y) * eased
            self.canvas.coords(player_id, x, y)
            if frame % 3 == 0:
                self.canvas.itemconfigure(player_id, image=walk_frames[(frame // 3) % len(walk_frames)])
            if frame < frame_count:
                frame += 1
                self.animation_after_id = self.root.after(frame_delay, advance_frame)
                return
            self.canvas.delete(player_id)
            self.animation_after_id = None
            on_complete()

        advance_frame()

    def draw_dice_sprite(self, frame_index):
        """투명 주사위 프레임을 보드판 위쪽 중앙에 표시한다."""
        self.canvas.delete("rolling_dice")
        sprite = self.dice_frames[frame_index]
        x = (525 - sprite.width()) // 2
        y = (self.board_top - sprite.height()) // 2
        self.canvas.create_image(x, y, image=sprite, anchor="nw", tags=("rolling_dice",))
        self.canvas.tag_raise("rolling_dice")

    def draw_dice_result(self, value):
        """주사위 애니메이션 뒤 실제 이동에 쓰인 눈을 보드 위에 표시한다."""
        size = 62
        x = (525 - size) / 2
        y = max(5, (self.board_top - size) / 2)
        self.canvas.create_rectangle(x, y, x + size, y + size, fill="#f7f3e8",
                                     outline="#536276", width=3, tags=("dice_result",))
        positions = {
            1: ((0.5, 0.5),),
            2: ((0.25, 0.25), (0.75, 0.75)),
            3: ((0.25, 0.25), (0.5, 0.5), (0.75, 0.75)),
            4: ((0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75)),
            5: ((0.25, 0.25), (0.75, 0.25), (0.5, 0.5), (0.25, 0.75), (0.75, 0.75)),
            6: ((0.25, 0.2), (0.75, 0.2), (0.25, 0.5), (0.75, 0.5), (0.25, 0.8), (0.75, 0.8)),
        }
        for x_ratio, y_ratio in positions[value]:
            cx, cy = x + size * x_ratio, y + size * y_ratio
            radius = 4
            self.canvas.create_oval(cx - radius, cy - radius, cx + radius, cy + radius,
                                    fill="#253247", outline="", tags=("dice_result",))

    def load_dice_frames(self):
        """투명 4×4 주사위 시트에서 애니메이션 프레임을 읽는다."""
        self.dice_sheet = tk.PhotoImage(file=str(Path(__file__).with_name("주사위.png")))
        columns = rows = 4
        if self.dice_sheet.width() % columns or self.dice_sheet.height() % rows:
            raise ValueError("주사위 스프라이트 시트는 4×4 프레임이어야 합니다.")
        frame_width = self.dice_sheet.width() // columns
        frame_height = self.dice_sheet.height() // rows
        frames = []
        for row in range(rows):
            for column in range(columns):
                frame = tk.PhotoImage(width=frame_width, height=frame_height)
                x1, y1 = column * frame_width, row * frame_height
                self.dice_sheet.tk.call(
                    str(frame), "copy", str(self.dice_sheet), "-from",
                    x1, y1, x1 + frame_width, y1 + frame_height, "-to", 0, 0)
                frames.append(frame.subsample(2, 2))
        return frames

    def animate_dice_roll(self, on_complete):
        """스프라이트 시트의 낙하 프레임을 순서대로 재생한다."""
        frame_index = 0
        frame_delay = 70

        def advance_frame():
            nonlocal frame_index
            if not self.root.winfo_exists():
                return
            self.draw_dice_sprite(frame_index)
            if frame_index + 1 < len(self.dice_frames):
                frame_index += 1
                self.animation_after_id = self.root.after(frame_delay, advance_frame)
                return
            self.animation_after_id = None
            on_complete()

        advance_frame()

    def finish_deployment_animation(self):
        """병사가 선택한 영토에 도착한 뒤 주둔 병사를 표시한다."""
        self.animation_running = False
        self.hidden_garrison = None
        self.render()
    def complete_turn(self):
        """이동이 끝나면 차례를 넘기고 화면을 갱신한다."""
        game = self.game
        previous_player = game.current_player
        game.advance_turn()
        if game.current_player != previous_player:
            self.deployment_locked = False
            self.selected_tile = None
            self.selected_source_tile = None
            self.transfer_to_player = False
            self.transfer_mode = False
            self.deploy_to_march = False
            self.march.set(0)
            self.deployments_this_turn = 0
            self.deploy_button.config(text="선택한 영토에 병력 배치")
            self.transfer_button.config(text="영토 간 병력 이동")
        self.animation_running = False
        self.render()
        if game.winner is not None:
            self.move_button.config(state="disabled")
            winner = "무승부" if game.winner == 0 else f"{PLAYER_NAMES[game.winner]} 승리"
            announcement = f"{winner}!"
            if announcement not in game.last_message:
                game.last_message += f"\n{announcement}"
            self.status_label.config(text=game.last_message)
        self.update_garrison_list()
        board_events = game.last_board_events
        game.last_board_events = []
        if game.winner in (1, 2):
            board_events = [f"{PLAYER_NAMES[game.winner]} 승리!"]
        if board_events:
            self.show_board_popup(board_events)

    def show_board_popup(self, events):
        """보드 상호작용 문구를 중앙에 크게 잠시 표시한다."""
        self.board_popup_message = "\n".join(events)
        if self.board_popup_after_id is not None:
            self.root.after_cancel(self.board_popup_after_id)
        self.draw_board_popup()
        self.board_popup_after_id = self.root.after(1800, self.clear_board_popup)

    def draw_board_popup(self):
        """궁서체 상호작용 문구를 보드 중앙의 강조 패널에 그린다."""
        if not self.board_popup_message:
            return
        self.canvas.delete("board_popup")
        center_x = 262.5
        center_y = self.board_top + 262.5
        line_count = self.board_popup_message.count("\n") + 1
        half_height = 34 + (line_count - 1) * 20
        self.canvas.create_rectangle(
            28, center_y - half_height, 497, center_y + half_height,
            fill="#17253a", outline="#f5d58a", width=3, tags=("board_popup",))
        self.canvas.create_text(
            center_x, center_y, text=self.board_popup_message,
            font=(GAMEPLAY_FONT, 26, "bold"), fill="#fff0c2",
            justify="center", width=450, tags=("board_popup",))

    def clear_board_popup(self):
        """표시 시간이 지난 상호작용 문구를 보드에서 지운다."""
        self.board_popup_after_id = None
        self.board_popup_message = None
        if self.root.winfo_exists():
            self.canvas.delete("board_popup")

    def on_board_click(self, event):
        """테스트 이동이나 항해 목적지를 보드 칸 클릭으로 지정한다."""
        margin, cell = 10.5, 72.15
        if event.x < margin or event.y < self.board_top + margin:
            return
        column = int((event.x - margin) // cell)
        row = int((event.y - self.board_top - margin) // cell)
        if not (0 <= row < BOARD_SIZE and 0 <= column < BOARD_SIZE):
            return
        if self.ship_destination_mode:
            self.select_ship_destination((row, column))
            return
        if not self.test_mode or self.animation_running or self.game.winner is not None:
            return
        player = self.game.players[self.game.current_player]
        if player["skip"]:
            player["skip"] = False
            self.game.last_message = "안개 때문에 이번 차례는 쉽니다."
            self.complete_turn()
            return
        if not self.deployment_locked:
            self.game.last_message = "병력 배치 완료를 누른 뒤 이동할 칸을 클릭하세요."
            self.render()
            return
        if (row, column) == player["position"]:
            self.game.last_message = "현재 위치와 다른 칸을 선택하세요."
            self.render()
            return
        try:
            march = int(self.march.get())
        except (ValueError, tk.TclError):
            self.game.last_message = "출정 병력을 100명 단위로 입력하세요."
            self.render()
            return
        if march < 0 or march % 100 or march > player["troops"]:
            self.game.last_message = "출정 병력은 보유 병력 안에서 0명부터 100명 단위로 정하세요."
            self.render()
            return
        self.animation_running = True
        result = self.game.move_to((row, column), march)
        self.game.last_message = result
        movement = self.game.last_player_movement
        self.animated_player_movement = movement
        self.render()
        if movement:
            self.animate_player(movement, lambda: self.finish_player_movement(movement))
        else:
            self.complete_turn()

    def select_ship_destination(self, position):
        """선택된 배의 목적지를 검증한 뒤 항해 애니메이션을 시작한다."""
        trip, message = self.game.sail_to(position)
        if trip is None:
            self.game.last_message = message
            self.render()
            self.status_label.config(text=message)
            return
        self.ship_destination_mode = False
        self.animated_ship_trip = trip
        self.game.last_message = message
        self.render()
        self.animate_ship(trip, self.finish_ship_voyage)

    def toggle_test_mode(self):
        """테스트 모드에서 보드 클릭 이동을 켜거나 끈다."""
        if self.animation_running or self.game.winner is not None:
            return
        self.test_mode = not self.test_mode
        if self.test_mode:
            self.game.last_message = "테스트 모드: 병력 배치 완료 후 보드 칸을 클릭해 이동하세요."
        else:
            self.game.last_message = "테스트 모드를 종료했습니다."
        self.render()

    def toggle_transfer_mode(self):
        """영토 사이 병력 이동 모드를 켜거나 취소한다."""
        if self.deployment_locked or self.animation_running:
            return
        self.transfer_mode = not self.transfer_mode
        self.selected_source_tile = None
        self.selected_tile = None
        self.transfer_to_player = False
        self.deploy_to_march = False
        if self.transfer_mode:
            self.deploy_button.config(text="선택 영토로 병력 이동")
            self.transfer_button.config(text="병력 이동 취소")
            self.game.last_message = "병력을 뺄 출발 영토를 선택하세요."
        else:
            self.deploy_button.config(text="선택한 영토에 병력 배치")
            self.transfer_button.config(text="영토 간 병력 이동")
            self.game.last_message = "영토 간 병력 이동을 취소했습니다."
        self.render()

    def select_transfer_source(self, position):
        """영토 이동에 사용할 출발 영토와 이동 가능 병력을 지정한다."""
        garrison = self.game.board[position[0]][position[1]]["garrison"]
        if garrison < 100:
            self.game.last_message = "출발 영토에 이동할 병력이 없습니다."
            self.render()
            return
        self.selected_source_tile = position
        self.selected_tile = None
        self.transfer_to_player = False
        amount = min(max(100, int(self.deploy_amount.get())), garrison // 100 * 100)
        self.deploy_amount.set(amount)
        self.game.last_message = "병력을 옮길 도착 영토를 선택하고 이동 병력을 정하세요."
        self.render()

    def on_garrison_select(self, _event=None):
        """우측 영토 목록에서 병력을 배치할 자기 영토를 선택한다."""
        selection = self.garrison_tree.selection()
        if not selection:
            return
        focused_item = self.garrison_tree.focus()
        selected_item = focused_item if focused_item in selection else selection[-1]
        parts = selected_item.split("-")
        if parts[0] == "march" and len(parts) == 2:
            player_id = int(parts[1])
            if player_id != self.game.current_player:
                self.selected_tile = None
                self.deploy_to_march = False
                self.deploy_hint.config(text="현재 차례 진영의 이동 부대를 선택하세요.")
                return
            if self.transfer_mode:
                if self.selected_source_tile is None:
                    self.game.last_message = "먼저 병력을 뺄 출발 영토를 선택하세요."
                else:
                    self.selected_tile = None
                    self.transfer_to_player = True
                    self.game.last_message = "이동 병력을 입력한 뒤 ‘선택 영토로 병력 이동’을 누르세요."
                self.render()
                return
            self.selected_tile = None
            self.selected_source_tile = None
            self.transfer_to_player = False
            self.transfer_mode = False
            self.deploy_button.config(text="선택한 영토에 병력 배치")
            self.transfer_button.config(text="영토 간 병력 이동")
            self.deploy_to_march = True
            available = self.game.players[player_id]["troops"]
            amount = min(self.march.get(), available)
            if amount == 0:
                amount = available // 100 * 100
            self.deploy_amount.set(amount)
            self.march.set(amount)
            self.garrison_tree.set(selected_item, "troops", f"{amount:,}명")
            self.deploy_hint.config(text="플레이어와 이동할 병력 수를 설정한 뒤 배치 버튼을 누르세요.")
            return
        if len(parts) != 4 or parts[0] != "territory":
            return
        player_id, row, column = map(int, parts[1:])
        if player_id != self.game.current_player:
            self.selected_tile = None
            self.deploy_to_march = False
            self.deploy_hint.config(text="현재 차례 진영의 영토를 선택하세요.")
            return
        position = (row, column)
        if self.transfer_mode:
            if self.selected_source_tile is None:
                self.select_transfer_source(position)
                return
            if position == self.selected_source_tile:
                self.game.last_message = "출발지와 다른 영토를 도착지로 선택하세요."
                self.render()
                return
            self.selected_tile = position
            self.transfer_to_player = False
            self.game.last_message = "이동 병력을 입력한 뒤 ‘선택 영토로 병력 이동’을 누르세요."
            self.render()
            return
        self.selected_tile = position
        self.deploy_to_march = False
        self.deploy_hint.config(text=f"선택: {row + 1}행 {column + 1}열 · 병력을 배치할 수 있습니다.")

    def on_deploy_amount_change(self, *_args):
        """이동 병력 대상으로 수량을 조절하면 목록에도 바로 반영한다."""
        if not self.deploy_to_march or not hasattr(self, "garrison_tree"):
            return
        try:
            amount = int(self.deploy_amount.get())
        except (ValueError, tk.TclError):
            return
        player_id = self.game.current_player
        if amount < 0 or amount > self.game.players[player_id]["troops"]:
            return
        self.march.set(amount)
        item_id = f"march-{player_id}"
        if self.garrison_tree.exists(item_id):
            self.garrison_tree.set(item_id, "troops", f"{amount:,}명")

    def on_deploy(self):
        """예비 병력을 배치하거나 영토 사이의 병력을 이동한다."""
        if self.deployment_locked or self.animation_running:
            return
        try:
            amount = int(self.deploy_amount.get())
        except (ValueError, tk.TclError):
            self.game.last_message = "배치 병력을 100명 단위로 입력하세요."
            self.render()
            return
        if self.deploy_to_march:
            player_id = self.game.current_player
            player = self.game.players[player_id]
            if amount > player["troops"]:
                self.game.last_message = "플레이어와 함께 이동할 병력은 현재 보유 병력 이내로 정하세요."
                self.render()
                return
            self.march.set(amount)
            self.deployments_this_turn += 1
            self.game.last_message = f"플레이어와 함께 이동할 병력을 {amount}명으로 정했습니다."
            self.render()
            return
        if self.transfer_mode:
            if self.selected_source_tile is None or (self.selected_tile is None and not self.transfer_to_player):
                self.game.last_message = "출발 영토와 도착 영토를 차례로 선택하세요."
                self.render()
                return
            destination = "player" if self.transfer_to_player else self.selected_tile
            self.game.last_message = self.game.transfer_garrison(
                self.selected_source_tile, destination, amount)
            deployment = self.game.last_deployment
            if deployment:
                self.deployments_this_turn += 1
                if deployment["destination_type"] == "player":
                    available = self.game.players[self.game.current_player]["troops"]
                    self.march.set(min(available, self.march.get() + amount))
                    self.selected_source_tile = None
                    self.selected_tile = None
                    self.transfer_to_player = False
                self.animation_running = True
                self.hidden_garrison = {deployment["origin"], deployment["destination"]}
                self.render()
                self.animate_soldier(deployment, self.finish_deployment_animation)
                return
            self.render()
            return
        self.game.last_message = self.game.deploy(self.selected_tile, amount)
        deployment = self.game.last_deployment
        if deployment:
            self.deployments_this_turn += 1
            self.animation_running = True
            self.hidden_garrison = {deployment["destination"]}
            self.render()
            self.animate_soldier(deployment, self.finish_deployment_animation)
            return
        self.render()

    def finish_deployment(self):
        """이번 차례의 병력 배치를 마치고 이동 방향을 고를 수 있게 한다."""
        player = self.game.players[self.game.current_player]
        if player["skip"] or self.animation_running:
            return
        self.deployment_locked = True
        self.game.last_message = ("병력 배치를 마쳤습니다. 이동할 보드 칸을 클릭하세요."
                                 if self.test_mode else
                                 "병력 배치를 마쳤습니다. 이동 방향을 선택하세요.")
        self.render()

    def surrender(self, player_id=None):
        """지정한 플레이어의 항복을 처리하고 상대방 승리를 표시한다."""
        if self.animation_running or self.game.winner is not None:
            return
        loser = player_id or self.game.current_player
        if loser not in (1, 2):
            return
        winner = 3 - loser
        self.game.winner = winner
        self.game.last_message = (
            f"{PLAYER_NAMES[loser]}이 항복하였습니다.\n{PLAYER_NAMES[winner]} 승리!"
        )
        self.render()
        self.status_label.config(text=self.game.last_message)
        self.move_button.config(state="disabled")
        self.surrender_button.config(state="disabled")
        self.show_board_popup([f"{PLAYER_NAMES[winner]} 승리!"])

    def update_garrison_list(self):
        """진영별 소유 영토와 영토마다 배치된 병력을 목록에 갱신한다."""
        kind_names = {"base": "영지", "fort": "거점", "land": "일반 영토"}
        items = {}
        def select_item(item_id):
            if self.garrison_tree.selection() != (item_id,):
                self.garrison_tree.selection_set(item_id)

        for player_id in (1, 2):
            moving_amount = self.march.get() if player_id == self.game.current_player else self.game.players[player_id]["troops"]
            total_troops = self.game.players[player_id]["troops"] + sum(
                tile["garrison"] for row in self.game.board for tile in row
                if tile["owner"] == player_id)
            moving_id = f"march-{player_id}"
            items[moving_id] = (PLAYER_NAMES[player_id],
                                ("플레이어와 함께 이동", f"{moving_amount:,}명", f"{total_troops:,}명"))
            if player_id == self.game.current_player and (
                    self.deploy_to_march or (self.transfer_mode and self.transfer_to_player)):
                select_item(moving_id)
            for row_index, row in enumerate(self.game.board):
                for column_index, tile in enumerate(row):
                    if tile["owner"] != player_id:
                        continue
                    territory = f"{row_index + 1}행 {column_index + 1}열 · {kind_names[tile['kind']]}"
                    item_id = f"territory-{player_id}-{row_index}-{column_index}"
                    if self.transfer_mode and self.selected_source_tile == (row_index, column_index):
                        territory = f"출발 · {territory}"
                    items[item_id] = (PLAYER_NAMES[player_id], (territory, f"{tile['garrison']:,}명", ""))
                    if player_id == self.game.current_player and self.selected_tile == (row_index, column_index):
                        select_item(item_id)
        wanted_ids = set(items)
        for item_id in self.garrison_tree.get_children():
            if item_id not in wanted_ids:
                self.garrison_tree.delete(item_id)
        for item_id, (owner_label, values) in items.items():
            if self.garrison_tree.exists(item_id):
                self.garrison_tree.item(item_id, text=owner_label, values=values,
                                        tags=(f"player{item_id.split('-')[1]}",))
            else:
                self.garrison_tree.insert("", "end", iid=item_id, text=owner_label, values=values,
                                          tags=(f"player{item_id.split('-')[1]}",))
        for index, item_id in enumerate(items):
            self.garrison_tree.move(item_id, "", index)

    def render(self):
        """보드 이미지 위에 영토, 특수 칸, 장수를 그린다."""
        game = self.game
        self.canvas.delete("all")
        self.canvas.create_image(0, self.board_top, image=self.board_image, anchor="nw")
        cell, margin = 72.15, 10.5
        active_ship_positions = {position for position, ship in game.ships.items()
                                 if ship["available"]}
        tile_sprite_keys = {"base": "base", "fort": "fort"}
        for r, row in enumerate(game.board):
            for c, tile in enumerate(row):
                x, y = margin + c * cell, self.board_top + margin + r * cell
                if self.selected_tile == (r, c):
                    self.canvas.create_rectangle(x + 2, y + 2, x + cell - 2, y + cell - 2,
                                                 outline="#f5d58a", width=3)
                if self.ship_destination_mode and self.game.pending_ship:
                    pending = self.game.pending_ship
                    enemy_position = game.players[3 - pending["player_id"]]["position"]
                    if ((r, c) != pending["position"] and (r, c) not in active_ship_positions
                            and (r, c) != enemy_position
                            and tile["owner"] in (0, pending["player_id"])):
                        self.canvas.create_rectangle(
                            x + 3, y + 3, x + cell - 3, y + cell - 3,
                            fill="", outline="#ffe28a", width=2, dash=(4, 2),
                            tags=("ship_destination",))
                color = {0: "#65748a", 1: "#23a99b", 2: "#df725e"}[tile["owner"]]
                if tile["owner"]:
                    self.canvas.create_rectangle(x + 4, y + 4, x + cell - 4, y + cell - 4,
                                                 fill=color, stipple="gray25", outline=color, width=2)
                tile_sprite = tile_sprite_keys.get(tile["kind"])
                if tile_sprite:
                    self.canvas.create_image(
                        x + cell / 2, y + cell / 2,
                        image=self.board_tile_sprites[tile_sprite],
                        anchor="center", tags=("tile_decoration",))
                effect_sprite = self.board_tile_sprites.get(tile["effect"])
                if effect_sprite:
                    self.canvas.create_image(
                        x + 4, y + 4, image=effect_sprite,
                        anchor="nw", tags=("tile_decoration",))

        for (ship_row, ship_column), ship in game.ships.items():
            if ship["available"]:
                ship_x = margin + ship_column * cell + cell / 2
                ship_y = self.board_top + margin + ship_row * cell + cell / 2
                self.canvas.create_image(ship_x, ship_y, image=self.ship_frames[1][0],
                                         anchor="center", tags=("ship",))

        for r, row in enumerate(game.board):
            for c, tile in enumerate(row):
                x, y = margin + c * cell, self.board_top + margin + r * cell
                for pid, player in game.players.items():
                    if player["position"] == (r, c):
                        movement = self.animated_player_movement
                        if (movement and movement["player_id"] == pid
                                and movement["destination"] == (r, c)):
                            continue
                        ship_trip = self.animated_ship_trip
                        if (ship_trip and ship_trip["player_id"] == pid
                                and ship_trip["destination"] == (r, c)):
                            continue
                        self.canvas.create_image(x + 18, y + 52,
                                                 image=self.player_sprites[pid], anchor="center",
                                                 tags=("player",))
        for r, row in enumerate(game.board):
            for c, tile in enumerate(row):
                if tile["garrison"] > 0 and (self.hidden_garrison is None or (r, c) not in self.hidden_garrison):
                    x, y = margin + c * cell, self.board_top + margin + r * cell
                    self.canvas.create_image(x + 54, y + 54,
                                             image=self.soldier_sprites[tile["owner"]], anchor="center",
                                             tags=("garrison",))
        self.canvas.tag_raise("garrison")
        if self.dice_value is not None:
            self.draw_dice_result(self.dice_value)
        self.turn_label.config(text=f"차례 {game.turn} / {MAX_TURNS} · {PLAYER_NAMES[game.current_player]}")
        self.status_label.config(text=game.last_message)
        self.update_garrison_list()
        for pid, player in game.players.items():
            lands, forts = game.territory_count(pid)
            self.stats[pid].config(text=f"{PLAYER_NAMES[pid]}   병력 {player['troops']:,}명\n영토 {lands}곳 · 거점 {forts}/3 · 수입 +{sum(100 for row in game.board for t in row if t['owner']==pid and t['kind'] in ('base','fort'))}명",
                                   fg="#72d4c5" if pid == 1 else "#ff9b88")
        player = game.players[game.current_player]
        march_maximum = player["troops"] // 100 * 100
        maximum = march_maximum
        if self.transfer_mode and self.selected_source_tile is not None:
            source = self.game.board[self.selected_source_tile[0]][self.selected_source_tile[1]]
            maximum = source["garrison"] // 100 * 100
        self.march_spin.config(to=march_maximum, state="normal" if self.deployment_locked and not self.animation_running else "disabled")
        if self.march.get() > march_maximum:
            self.march.set(march_maximum)
        can_deploy = player["troops"] >= 100
        if self.transfer_mode:
            has_destination = self.selected_tile is not None or self.transfer_to_player
            can_deploy = (self.selected_source_tile is not None and has_destination and maximum >= 100)
        game_active = game.winner is None
        self.deploy_spin.config(to=max(100, maximum), state="normal" if game_active and not self.deployment_locked and not self.animation_running and can_deploy and not player["skip"] else "disabled")
        self.deploy_button.config(state="normal" if game_active and not self.deployment_locked and not self.animation_running and can_deploy and not player["skip"] else "disabled")
        self.transfer_button.config(state="normal" if game_active and not self.deployment_locked and not self.animation_running and not player["skip"] else "disabled")
        self.finish_deployment_button.config(state="normal" if game_active and not self.deployment_locked and not self.animation_running and not player["skip"] else "disabled")
        for button in self.direction_buttons:
            button.config(state="normal" if game_active and self.deployment_locked
                          and not self.animation_running and not self.test_mode else "disabled")
        self.finish_deployment_button.config(
            text="배치 완료 · 테스트 이동" if self.test_mode else "배치 완료 · 방향 선택")
        self.move_button.config(
            text="테스트 모드 · 보드 칸 클릭" if self.test_mode else "주사위 굴리고 이동",
            state="disabled" if self.test_mode else
            ("normal" if game.winner is None and (self.deployment_locked or player["skip"])
             and not self.animation_running else "disabled"))
        self.test_button.config(
            text="테스트 모드 종료" if self.test_mode else "테스트 모드 시작",
            state="normal" if game.winner is None and not self.animation_running else "disabled",
            bg="#247d77" if self.test_mode else "#496078")
        self.surrender_button.config(
            text=f"{PLAYER_NAMES[game.current_player]} 항복",
            state="normal" if game.winner is None and not self.animation_running else "disabled")
        if self.test_mode:
            hint = ("테스트 모드: 이동할 보드 칸을 클릭하세요."
                    if self.deployment_locked else
                    "테스트 모드: 병력 배치 완료를 누른 뒤 이동할 칸을 클릭하세요.")
        elif self.transfer_mode and self.selected_source_tile is None:
            hint = "병력을 옮길 출발 영토를 선택하세요."
        elif self.transfer_mode and self.transfer_to_player:
            hint = (f"{self.selected_source_tile[0] + 1}행 {self.selected_source_tile[1] + 1}열에서 "
                    "플레이어의 출정 병력으로 옮깁니다.")
        elif self.transfer_mode and self.selected_tile is None:
            hint = f"출발지: {self.selected_source_tile[0] + 1}행 {self.selected_source_tile[1] + 1}열 · 도착 영토 또는 플레이어를 선택하세요."
        elif self.transfer_mode:
            hint = (f"{self.selected_source_tile[0] + 1}행 {self.selected_source_tile[1] + 1}열에서 "
                    f"{self.selected_tile[0] + 1}행 {self.selected_tile[1] + 1}열로 병력을 옮깁니다.")
        else:
            hint = (f"선택: {self.selected_tile[0] + 1}행 {self.selected_tile[1] + 1}열 · 이번 턴 {self.deployments_this_turn}회 배치 · 추가 배치 가능"
                    if self.selected_tile else "자신의 영토를 클릭하세요. 배치 완료 전까지 여러 번 배치할 수 있습니다.")
        self.deploy_hint.config(text=hint)
        if self.board_popup_message:
            self.draw_board_popup()


def main():
    if "--cli" in sys.argv:
        UnRonCheonHa().run()
        return
    root = tk.Tk()
    GameWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
