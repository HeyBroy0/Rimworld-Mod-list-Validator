Feature: world view

  Scenario: world view navigation remains responsive
    Given the save "test-colony" is loaded
    When I open the world view
    And I move the world camera to tile 0
    Then the world camera is looking at tile 0
    When I close the world view
    Then the engine is alive
    And no errors were logged
