Feature: startup health

  Scenario: the game reaches a usable main menu without startup errors
    Given the main menu is open
    Then no errors were logged while the game started
