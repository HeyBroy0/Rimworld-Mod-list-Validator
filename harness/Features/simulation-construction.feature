Feature: colony simulation and designators

  Background:
    Given the save "test-colony" is loaded

  Scenario: the simulation advances without a new error
    When I wait 60 ticks
    Then the engine is alive
    And no errors were logged

  Scenario: stockpile and construction designators create the expected plans
    When I create a stockpile from (150, 160) to (152, 162)
    Then a stockpile covers (151, 161)
    When I use the build designator for "Wall" at (143, 150)
    Then a blueprint for "Wall" is at (143, 150)
    And no errors were logged
