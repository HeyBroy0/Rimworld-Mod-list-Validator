Feature: colony persistence

  Scenario: pawn skill state survives save and reload
    Given the save "test-colony" is loaded
    And a colonist "Validator" exists
    When "Validator" skill "Construction" is set to level 12
    And I save and reload
    Then "Validator" has skill "Construction" at level 12
    And no errors were logged
