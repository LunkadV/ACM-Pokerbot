import random
import json
from collections import Counter
from pokerbot.evaluator import eval_hand  # Your evaluator function


# ------------------------------
# Opponent Tracking Class
# ------------------------------
class OtherPlayer:
    def __init__(self, playerID, money=0):
        self.playerID = playerID
        self.CallVFold = []  # 1 for call, 0 for fold
        self.RaiseVCheck = []  # 1 for raise, 0 for check
        self.PercOfBet = []  # Bet amount relative to their total money
        self.money = money

    def called(self, money):
        self.CallVFold.append(1)
        if self.money:
            self.PercOfBet.append(money / self.money)
        else:
            self.PercOfBet.append(0)

    def folded(self):
        self.CallVFold.append(0)

    def raised(self, money):
        self.RaiseVCheck.append(1)
        if self.money:
            self.PercOfBet.append(money / self.money)
        else:
            self.PercOfBet.append(0)

    def checked(self):
        self.RaiseVCheck.append(0)

    def callVsFold(self):
        if not self.CallVFold:
            return 0
        return sum(self.CallVFold) / len(self.CallVFold)

    def raiseVsCheck(self):
        if not self.RaiseVCheck:
            return 0
        return sum(self.RaiseVCheck) / len(self.RaiseVCheck)

    def percOfTot(self):
        if not self.PercOfBet:
            return 0
        return sum(self.PercOfBet) / len(self.PercOfBet)

    def update_money(self, new_money):
        self.money = new_money


# ------------------------------
# JSON Opponent Management Function
# ------------------------------
def process_game_state(game_state_json, players_dict=None):
    """
    Process a game state JSON and manage OtherPlayer objects.

    Args:
        game_state_json: The JSON containing game state information.
        players_dict: Dictionary of existing OtherPlayer objects (default: empty dict).

    Returns:
        Updated dictionary of OtherPlayer objects.
    """
    if players_dict is None:
        players_dict = {}

    # Parse the game state if needed.
    if isinstance(game_state_json, str):
        game_state = json.loads(game_state_json)
    else:
        game_state = game_state_json

    # Extract state information.
    state = game_state.get("state", {})
    player_list = state.get("players", [])

    # Process each player.
    for player_data in player_list:
        player_id = player_data.get("id")
        if not player_id:
            continue  # Skip if no valid ID.

        if player_id not in players_dict:
            new_player = OtherPlayer(player_id, player_data.get("stackSize", 0))
            players_dict[player_id] = new_player
        else:
            player = players_dict[player_id]
            player.update_money(player_data.get("stackSize", player.money))
            # Record actions (simplified logic)
            if player_data.get("folded", False):
                player.folded()
            elif player_data.get("bet", 0) > 0:
                if player_data.get("bet") == state.get("currentBet", 0):
                    player.called(player_data.get("bet", 0))
                else:
                    player.raised(player_data.get("bet", 0))
            else:
                player.checked()

    return players_dict


# ------------------------------
# Helper Functions for Strategy
# ------------------------------
def count_consecutive(values):
    """Return the length of the longest run of consecutive numbers."""
    if not values:
        return 0
    max_run = 1
    current_run = 1
    for i in range(1, len(values)):
        if values[i] == values[i - 1] + 1:
            current_run += 1
        else:
            max_run = max(max_run, current_run)
            current_run = 1
    return max(max_run, current_run)


def has_flush_draw(cards):
    """Return True if there is exactly a 4-card flush draw in the given cards."""
    suits = [card['_suit'] for card in cards]
    suit_counts = Counter(suits)
    return any(count == 4 for count in suit_counts.values())


def get_rank(card, value_map):
    """
    Returns a valid rank (as an uppercase string) for a card.
    If card['_rank'] is a list, returns the first element that exists in value_map.
    """
    r = card.get('_rank')
    if isinstance(r, list):
        for elem in r:
            candidate = str(elem).upper()
            if candidate in value_map:
                return candidate
        return str(r[0]).upper()
    else:
        return str(r).upper()


def get_opponent_aggression(opp):
    """
    If opp is an instance of OtherPlayer, compute aggression based on its stats;
    otherwise, fallback to a dictionary-based calculation.
    """
    if hasattr(opp, "callVsFold"):
        aggression = (opp.callVsFold() + opp.raiseVsCheck() + opp.percOfTot()) / 3
        return aggression
    else:
        stack = opp.get("stackSize", 1)
        return opp.get("currentBet", 0) / stack if stack > 0 else 0


# ------------------------------
# Strategy Function
# ------------------------------
# Mapping for hand strength.
HAND_STRENGTH = {
    "High Card": 1,
    "One Pair": 2,
    "Two Pair": 3,
    "Three of a Kind": 4,
    "Straight": 5,
    "Flush": 6,
    "Full House": 7,
    "Four of a Kind": 8,
    "Straight Flush": 9,
    "Royal Flush": 10
}


def strat_action(game_state, debug=False):
    """
    A weighted strategy function that considers:
      - Current hand strength and draw potential,
      - Pot odds and an approximate EV for calling,
      - Stack-to-Pot Ratio (SPR),
      - Opponent metrics (using OtherPlayer stats if available).

    Returns a dictionary {"action": <str>, "amount": <int>}.
    Debug output is printed if debug=True.
    """
    # Extract game state.
    hole_cards = game_state.get("holeCards", [])
    community_cards = game_state.get("communityCards", [])
    pot = game_state.get("pot", 0)
    current_bet = game_state.get("currentBet", 0)
    available_actions = game_state.get("availableActions", [])
    min_raise = game_state.get("minRaise", 0)
    max_bet = game_state.get("maxBet", 0)
    my_stack = game_state.get("stackSize", 1000)
    opponents = game_state.get("opponents", [])

    if debug:
        print("=== Game State ===")
        print("Hole Cards:", hole_cards)
        print("Community Cards:", community_cards)
        print("Pot:", pot, "Current Bet:", current_bet)
        print("Available Actions:", available_actions)
        print("Min Raise:", min_raise, "Max Bet:", max_bet)
        print("My Stack:", my_stack)
        if opponents:
            print("Opponents:", opponents)

    # Evaluate current hand.
    hand_type = eval_hand(hole_cards, community_cards)
    hand_strength = HAND_STRENGTH.get(hand_type, 1)
    normalized_hand = (hand_strength - 1) / 9.0

    if debug:
        print("\nEvaluated Hand:", hand_type, "(Strength =", hand_strength, ")")
        print("Normalized Hand Strength:", normalized_hand)

    # Evaluate drawing potential.
    all_cards = hole_cards + community_cards
    draw_bonus = 0.0
    if has_flush_draw(all_cards):
        draw_bonus += 0.15
        if debug:
            print("Flush Draw Bonus: +0.15")

    value_map = {
        "2": 2, "3": 3, "4": 4, "5": 5, "6": 6,
        "7": 7, "8": 8, "9": 9, "10": 10, "T": 10,
        "J": 11, "Q": 12, "K": 13, "A": 14
    }
    try:
        numeric_values = sorted(set(value_map[get_rank(card, value_map)] for card in all_cards))
    except KeyError:
        if debug:
            print("Error: Invalid card value encountered.")
        return {"action": "fold", "amount": 0}

    consec = count_consecutive(numeric_values)
    if consec == 4:
        draw_bonus += 0.10
        if debug:
            print("Open-ended Straight Draw Bonus: +0.10")
    elif consec == 3:
        draw_bonus += 0.05
        if debug:
            print("Gutshot Straight Draw Bonus: +0.05")

    adjusted_strength = min(1.0, normalized_hand + draw_bonus)

    # --- Cheap Call Adjustment ---
    bet_cost_ratio = current_bet / my_stack if my_stack > 0 else 0
    if bet_cost_ratio < 0.05:
        adjusted_strength = min(1.0, adjusted_strength + 0.3)
        if debug:
            print("Cheap call adjustment applied. New Adjusted Strength:", adjusted_strength)

    if debug:
        print("Total Draw Bonus:", draw_bonus)
        print("Adjusted Strength:", adjusted_strength)

    # Calculate Pot Odds.
    call_odds = current_bet / (pot + current_bet) if current_bet > 0 else 0
    if debug:
        print("Call Odds (ratio):", call_odds)

    # Estimate EV for calling.
    if current_bet > 0:
        ev_call = adjusted_strength * (pot + current_bet) - current_bet
    else:
        ev_call = pot * adjusted_strength
    if debug:
        print("Estimated EV for calling:", ev_call)

    # Compute effective stack and SPR.
    effective_stack = my_stack
    if opponents:
        opp_stacks = []
        for opp in opponents:
            if hasattr(opp, "money"):
                opp_stacks.append(opp.money)
            else:
                opp_stacks.append(opp.get("stackSize", my_stack))
        if opp_stacks:
            effective_stack = min(my_stack, min(opp_stacks))
    spr = effective_stack / pot if pot > 0 else 100
    if debug:
        print("Effective Stack:", effective_stack)
        print("Stack-to-Pot Ratio (SPR):", spr)

    # Compute Opponent Aggression Factor.
    aggression_values = []
    if opponents:
        for opp in opponents:
            aggression_values.append(get_opponent_aggression(opp))
    opponent_factor = max(aggression_values) if aggression_values else 0
    if debug:
        print("Opponent Aggression Factor:", opponent_factor)

    if not available_actions or (len(available_actions) == 1 and available_actions[0] == "fold"):
        if debug:
            print("No viable actions; folding.")
        return {"action": "fold", "amount": 0}

    # --- Base Weights ---
    base_fold = 20 * (1 - adjusted_strength)
    base_check = 50 * (1 - adjusted_strength)
    base_call = 40 * (1 - adjusted_strength) + 40
    base_bet = 120 * adjusted_strength
    base_raise = 120 * adjusted_strength

    action_weights = {}
    if "fold" in available_actions:
        action_weights["fold"] = base_fold
    if "check" in available_actions:
        action_weights["check"] = base_check
    if "call" in available_actions:
        action_weights["call"] = base_call
    if "bet" in available_actions:
        action_weights["bet"] = base_bet
    if "raise" in available_actions:
        action_weights["raise"] = base_raise

    # --- EV and Bet-Cost Adjustments ---
    if ev_call > -0.1 or bet_cost_ratio < 0.1:
        call_multiplier = 1.3
        bet_multiplier = 1.2
        raise_multiplier = 1.2
        fold_multiplier = 0.8
    else:
        call_multiplier = 0.9
        bet_multiplier = 0.9
        raise_multiplier = 0.9
        fold_multiplier = 1.3

    if "call" in action_weights:
        action_weights["call"] *= call_multiplier
    if "bet" in action_weights:
        action_weights["bet"] *= bet_multiplier
    if "raise" in action_weights:
        action_weights["raise"] *= raise_multiplier
    if "fold" in action_weights:
        action_weights["fold"] *= fold_multiplier

    if call_odds > 0.4:
        if "call" in action_weights:
            action_weights["call"] *= 0.9
        if "bet" in action_weights:
            action_weights["bet"] *= 0.95
        if "raise" in action_weights:
            action_weights["raise"] *= 0.95

    if opponent_factor > 0.3 and adjusted_strength < 0.5:
        if "fold" in action_weights:
            action_weights["fold"] *= 1.2
        if "bet" in action_weights:
            action_weights["bet"] *= 0.8
        if "raise" in action_weights:
            action_weights["raise"] *= 0.8
        if "call" in action_weights:
            action_weights["call"] *= 0.9

    if spr > 10:
        if "bet" in action_weights:
            action_weights["bet"] *= 1.1
        if "raise" in action_weights:
            action_weights["raise"] *= 1.1
    elif spr < 5:
        if "bet" in action_weights:
            action_weights["bet"] *= 0.9
        if "raise" in action_weights:
            action_weights["raise"] *= 0.9

    if debug:
        print("\nAction Weights:")
        for act, wt in action_weights.items():
            print(f"  {act}: {wt}")

    actions = list(action_weights.keys())
    weights = list(action_weights.values())
    chosen_action = random.choices(actions, weights=weights, k=1)[0]

    def weighted_bet_amount():
        # Toned-down aggression: scale the computed bet by an overall factor.
        AGGRESSION_SCALE = 0.5  # Reduces the final bet size
        if min_raise > 0 and max_bet >= min_raise:
            base_amount = int(min_raise + adjusted_strength * (max_bet - min_raise))
            variation = int(base_amount * 0.2)
            raw_amount = base_amount + random.randint(-variation, variation)
            scaled_amount = int(raw_amount * AGGRESSION_SCALE)
            # Ensure the amount is within allowed bounds and, for example, not more than 25% of my_stack.
            return max(min_raise, min(scaled_amount, max_bet, int(my_stack * 0.25)))
        return max(1, min_raise)

    amount = 0
    if chosen_action in ["bet", "raise"]:
        amount = weighted_bet_amount()

    if debug:
        print("\nChosen Action:", chosen_action, "with amount", amount)

    return {"action": chosen_action, "amount": amount}